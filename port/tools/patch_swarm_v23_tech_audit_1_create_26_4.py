#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for Create-Suite-26.4.jar (merged-suites-v5).

Deep Tech-Mod Audit (Slice 1 — com/simibubi/create/ core kinetics, contraptions,
machines, logistics, SDL3 UI, tick & render allocations):

P0 MC 26.4 SDL3 Mouse Bugs (`1=Left, 2=Middle, 3=Right`):
  1. ClipboardScreen.mouseClicked(DDI)Z & mouseDragged(DDIDD)Z: `button != 0` -> `button != 1`.
  2. RadialToolboxMenu.mouseClicked(DDI)Z: `button == 0` -> `1`, `button == 1` -> `3`.
  3. StockKeeperCategoryScreen.action(GuiGraphicsExtractor, DDI)Z: 5x `click == 0` -> `click == 1`.

P1 Server Stability / NPE / Chunk-Force-Load / Math Bugs:
  4. ChainConveyorBlockEntity.tick()V: guard 3x neighbor `getBlockEntity` with `isLoaded`,
     null-check `connectionStats.get(conn)` before reading `tangentAngle`.
  5. KineticNetwork.calculateCapacity()F & calculateStress()F: skip unloaded chunks via
     `checkLoadedBeStatus` (no force-loads, no false removal, no null-level NPE).
  6. ThresholdSwitchBlockEntity.updateCurrentLevel()V: guard `max <= min` division-by-zero
     AND replace per-slot `COMPAT.stream().filter().map().findFirst().orElseGet()` with
     zero-alloc indexed loop (`boolean found` preserves exact Optional fallback semantics).

P1/P2 Tick & Render Allocation / Stream / `betweenClosedStream` Elimination:
  7. BeltBlockEntity.tick()V: skip `new ArrayList<>()`, 2 lambdas & `forEach` when `passengers.isEmpty()`.
  8. MountedStorageManager.tick()V: fast-exit when `syncedItems` and `syncedFluids` are both empty.
  9. AirCurrent.findEntities()V: fast-exit returning `Collections.emptyList()` when `maxDistance < 0.25f`,
     skip redundant `caughtEntities.clear()` before overwrite.
 10. CrushingWheelControllerBlockEntity.tick()V: replace `new AABB(worldPosition).inflate(0.5)` with
     zero-alloc primitive overlap check.
 11. ControlsServerHandler.tick()V: replace `keys.stream().map(Pair::getSecond).toList()`.
 12. FactoryPanelBehaviour.tickRequests()V: replace `activeCraftingArrangement.stream().map(...).toList()`.
 13. SawBlockEntity.getRecipes()List: replace `recipes.stream().filter().filter().filter().collect(...)`.
 14. GaugeVisual.updateLight(F)V: replace `faces.stream().flatMap(Couple::stream).toArray(...)`.
 15. KineticBlockEntity.addPropagationLocations: triple int loop replacing `betweenClosedStream`.
 16. SimpleKineticBlockEntity.addPropagationLocations: triple int loop replacing `betweenClosedStream`.
 17. FluidManipulationBehaviour.scheduleUpdatesInAffectedArea: primitive loop + `MutableBlockPos`.
 18. ContraptionCollider.getPotentiallyCollidedShapes: primitive loop + `MutableBlockPos` + single `blocks.get`.
 19. SlidingDoorRenderer.renderSafe: cache `DoubleBlockHalf.values()`.
 20. BasinRenderer.renderSafe: skip `new CreateItemStackHandler()` when `itemCapability == null`;
     return before `outPos` `Vec3` allocs + `getBlockState` when `visualizedOutputItems.isEmpty()`.
 21. ShadowRenderHelper.renderShadow: primitive loop + `MutableBlockPos` replacing `betweenClosed`.
 22. TreeCutter.findTree & forNeighbours: primitive loops replacing `betweenClosedStream`.

All bytecode transformations use OW2 ASM 9.x `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
explicit `Opcodes.F_NEW` frames (never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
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

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")
HELPER_ENTRY = "com/simibubi/create/foundation/OalgoCreateAuditHelper.class"
MARKER_FILE = "META-INF/oalgo-tech-audit-1-create.marker"
MARKER_VALUE = b"v23-tech-audit-1-create-26.4:1\n"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCreateTechAudit1 {
    static final String H = "com/simibubi/create/foundation/OalgoCreateAuditHelper";
    static final String H_ENTRY = H + ".class";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String RANDOM_SRC = "net/minecraft/util/RandomSource";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BBOX = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    static final String AXIS = "net/minecraft/core/Direction$Axis";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String COMP_TYPE = "net/minecraft/core/component/DataComponentType";
    static final String DATA_COMPS = "net/minecraft/core/component/DataComponents";
    static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String TRANSFER_HELPER = "com/simibubi/create/foundation/transfer/TransferHelper";
    static final String TS_COMPAT = "com/simibubi/create/compat/thresholdSwitch/ThresholdSwitchCompat";
    static final String KINETIC_BE = "com/simibubi/create/content/kinetics/base/KineticBlockEntity";
    static final String PAIR = "net/createmod/catnip/api/data/Pair";
    static final String COUPLE = "net/createmod/catnip/api/data/Couple";
    static final String BIG_STACK = "com/simibubi/create/content/logistics/BigItemStack";
    static final String FILTER_BEH = "com/simibubi/create/foundation/blockEntity/behaviour/filtering/FilteringBehaviour";
    static final String RECIPE_CONDS = "com/simibubi/create/foundation/recipe/RecipeConditions";
    static final String ALL_RECIPES = "com/simibubi/create/AllRecipeTypes";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String FLAT_LIT = "dev/engine_room/flywheel/lib/instance/FlatLit";
    static final String CONTRAPTION = "com/simibubi/create/content/contraptions/Contraption";
    static final String STRUCT_INFO = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo";
    static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    static final String DLINE_CONS = "net/minecraft/world/phys/shapes/Shapes$DoubleLineConsumer";
    static final String DOUBLE_HALF = "net/minecraft/world/level/block/state/properties/DoubleBlockHalf";
    static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";

    static final String[] TARGET_ENTRIES = {
        "com/simibubi/create/content/equipment/clipboard/ClipboardScreen.class",
        "com/simibubi/create/content/equipment/toolbox/RadialToolboxMenu.class",
        "com/simibubi/create/content/logistics/stockTicker/StockKeeperCategoryScreen.class",
        "com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorBlockEntity.class",
        "com/simibubi/create/content/kinetics/KineticNetwork.class",
        "com/simibubi/create/content/redstone/thresholdSwitch/ThresholdSwitchBlockEntity.class",
        "com/simibubi/create/content/kinetics/belt/BeltBlockEntity.class",
        "com/simibubi/create/content/contraptions/MountedStorageManager.class",
        "com/simibubi/create/content/kinetics/fan/AirCurrent.class",
        "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlockEntity.class",
        "com/simibubi/create/content/contraptions/actors/trainControls/ControlsServerHandler.class",
        "com/simibubi/create/content/logistics/factoryBoard/FactoryPanelBehaviour.class",
        "com/simibubi/create/content/kinetics/saw/SawBlockEntity.class",
        "com/simibubi/create/content/kinetics/gauge/GaugeVisual.class",
        "com/simibubi/create/content/kinetics/base/KineticBlockEntity.class",
        "com/simibubi/create/content/kinetics/simpleRelays/SimpleKineticBlockEntity.class",
        "com/simibubi/create/content/fluids/transfer/FluidManipulationBehaviour.class",
        "com/simibubi/create/content/contraptions/ContraptionCollider.class",
        "com/simibubi/create/content/decoration/slidingDoor/SlidingDoorRenderer.class",
        "com/simibubi/create/content/processing/basin/BasinRenderer.class",
        "com/simibubi/create/foundation/render/ShadowRenderHelper.class",
        "com/simibubi/create/content/kinetics/saw/TreeCutter.class"
    };

    public static void main(String[] args) throws Exception {
        try {
            run(args);
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static void run(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = args.length >= 3 ? Path.of(args[2]) : null;

        int patchedCount = 0;
        int alreadyCount = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            boolean hasHelper = zf.getEntry(H_ENTRY) != null;
            for (String entry : TARGET_ENTRIES) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) {
                    System.err.println("ERROR: missing target entry: " + entry);
                    System.exit(2);
                }
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int status = patchClass(entry, cn); // 0=already, 1=patched
                if (status == 0) {
                    alreadyCount++;
                } else {
                    byte[] out = writeAndVerify(cn);
                    replacements.put(entry, out);
                    patchedCount++;
                }
            }
            if (!hasHelper || patchedCount > 0) {
                ClassNode helper = buildHelper();
                byte[] hBytes = writeAndVerify(helper);
                if (!hasHelper) {
                    replacements.put(H_ENTRY, hBytes);
                }
            }
            if ("check".equals(mode)) {
                if (patchedCount == 0 && hasHelper) {
                    System.out.println("ALREADY_PATCHED (" + alreadyCount + "/" + TARGET_ENTRIES.length + ")");
                    System.exit(0);
                } else if (patchedCount == TARGET_ENTRIES.length && !hasHelper) {
                    System.out.println("UNPATCHED (pending=" + patchedCount + ", already=" + alreadyCount + ")");
                    System.exit(1);
                } else {
                    System.out.println("PARTIAL (pending=" + patchedCount + ", already=" + alreadyCount + ", helper=" + hasHelper + ")");
                    System.exit(1);
                }
            }
            if ("apply".equals(mode)) {
                if (replacements.isEmpty()) {
                    System.out.println("ALREADY_PATCHED (" + alreadyCount + "/" + TARGET_ENTRIES.length + ")");
                    System.exit(0);
                }
                Files.createDirectories(outDir);
                for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
                    Path dst = outDir.resolve(e.getKey());
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, e.getValue());
                }
                System.out.println("PATCHED (written=" + replacements.size() + ", classes=" + patchedCount + ", already=" + alreadyCount + ")");
                System.exit(0);
            }
        }
        System.err.println("ERROR: unknown mode " + mode);
        System.exit(2);
    }

    static void dropExistingFrameAt(MethodNode mn, AbstractInsnNode anchor) {
        AbstractInsnNode s = anchor;
        while (s != null && (s instanceof LabelNode || s instanceof LineNumberNode)) {
            s = s.getNext();
        }
        if (s instanceof FrameNode) {
            mn.instructions.remove(s);
        }
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        CheckClassAdapter cca = new CheckClassAdapter(cw, false);
        try {
            cn.accept(cca);
        } catch (Throwable t) {
            throw new IllegalStateException("CheckClassAdapter failed on " + cn.name + ": " + t.getMessage(), t);
        }
        byte[] bytes = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    static boolean callsHelper(MethodNode mn, String hName) {
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(H) && mi.name.equals(hName)) return true;
        }
        return false;
    }

    static boolean getsHelperField(MethodNode mn, String fName) {
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.owner.equals(H) && fi.name.equals(fName)) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static void replaceBody(MethodNode mn, InsnList body) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(body);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static int patchClass(String entry, ClassNode cn) {
        return switch (entry) {
            case "com/simibubi/create/content/equipment/clipboard/ClipboardScreen.class" -> patchClipboard(cn);
            case "com/simibubi/create/content/equipment/toolbox/RadialToolboxMenu.class" -> patchRadialToolbox(cn);
            case "com/simibubi/create/content/logistics/stockTicker/StockKeeperCategoryScreen.class" -> patchStockKeeperCategory(cn);
            case "com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorBlockEntity.class" -> patchChainConveyor(cn);
            case "com/simibubi/create/content/kinetics/KineticNetwork.class" -> patchKineticNetwork(cn);
            case "com/simibubi/create/content/redstone/thresholdSwitch/ThresholdSwitchBlockEntity.class" -> patchThresholdSwitch(cn);
            case "com/simibubi/create/content/kinetics/belt/BeltBlockEntity.class" -> patchBelt(cn);
            case "com/simibubi/create/content/contraptions/MountedStorageManager.class" -> patchMountedStorage(cn);
            case "com/simibubi/create/content/kinetics/fan/AirCurrent.class" -> patchAirCurrent(cn);
            case "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlockEntity.class" -> patchCrushingWheel(cn);
            case "com/simibubi/create/content/contraptions/actors/trainControls/ControlsServerHandler.class" -> patchControlsServer(cn);
            case "com/simibubi/create/content/logistics/factoryBoard/FactoryPanelBehaviour.class" -> patchFactoryPanel(cn);
            case "com/simibubi/create/content/kinetics/saw/SawBlockEntity.class" -> patchSaw(cn);
            case "com/simibubi/create/content/kinetics/gauge/GaugeVisual.class" -> patchGaugeVisual(cn);
            case "com/simibubi/create/content/kinetics/base/KineticBlockEntity.class" -> patchKineticBE(cn);
            case "com/simibubi/create/content/kinetics/simpleRelays/SimpleKineticBlockEntity.class" -> patchSimpleKineticBE(cn);
            case "com/simibubi/create/content/fluids/transfer/FluidManipulationBehaviour.class" -> patchFluidManip(cn);
            case "com/simibubi/create/content/contraptions/ContraptionCollider.class" -> patchContraptionCollider(cn);
            case "com/simibubi/create/content/decoration/slidingDoor/SlidingDoorRenderer.class" -> patchSlidingDoorRenderer(cn);
            case "com/simibubi/create/content/processing/basin/BasinRenderer.class" -> patchBasinRenderer(cn);
            case "com/simibubi/create/foundation/render/ShadowRenderHelper.class" -> patchShadowRender(cn);
            case "com/simibubi/create/content/kinetics/saw/TreeCutter.class" -> patchTreeCutter(cn);
            default -> throw new IllegalStateException("Unhandled: " + entry);
        };
    }

    // 1. ClipboardScreen: mouseClicked(DDI)Z & mouseDragged(DDIDD)Z SDL3 Left 0->1
    static int patchClipboard(ClassNode cn) {
        int changed = 0;
        for (String[] spec : new String[][] {{"mouseClicked", "(DDI)Z"}, {"mouseDragged", "(DDIDD)Z"}}) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            boolean already = false, did = false;
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                    AbstractInsnNode n1 = nextReal(i);
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                    if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ) {
                        already = true;
                        break;
                    }
                    if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        ji.setOpcode(Opcodes.IF_ICMPEQ);
                        mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                        did = true;
                        break;
                    }
                }
            }
            if (did) changed++;
            else if (!already) throw new IllegalStateException("ClipboardScreen." + spec[0] + " unexpected bytecode");
        }
        return changed > 0 ? 1 : 0;
    }

    // 2. RadialToolboxMenu: mouseClicked(DDI)Z SDL3 0->1, 1->3
    static int patchRadialToolbox(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(DDI)Z");
        boolean hit0 = false, hit1 = false, already1 = false, already3 = false;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                AbstractInsnNode n1 = nextReal(i);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                    hit0 = true;
                } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    // Distinguish already-patched vs original button==1: original has state check right after,
                    // patched has SELECT_ITEM check after the 3rd jump. Check if next button check is ICONST_3.
                    if (!hit0 && !already1) {
                        already1 = true;
                    } else {
                        ((InsnNode) n1).getPrevious();
                        mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                        hit1 = true;
                    }
                } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_3 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    already3 = true;
                }
            }
        }
        if (hit0 && hit1) return 1;
        if (already1 && already3 && !hit0 && !hit1) return 0;
        throw new IllegalStateException("RadialToolboxMenu unexpected: hit0=" + hit0 + " hit1=" + hit1 + " a1=" + already1 + " a3=" + already3);
    }

    // 3. StockKeeperCategoryScreen: action(GuiGraphicsExtractor, DDI)Z 5x click==0 -> click==1
    static int patchStockKeeperCategory(ClassNode cn) {
        MethodNode mn = findMethod(cn, "action", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;DDI)Z");
        int patched = 0, already = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                AbstractInsnNode n1 = nextReal(i);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                    patched++;
                } else if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    already++;
                }
            }
        }
        if (patched == 5 && already == 0) return 1;
        if (patched == 0 && already == 5) return 0;
        throw new IllegalStateException("StockKeeperCategoryScreen.action unexpected: patched=" + patched + " already=" + already);
    }

    // 4. ChainConveyorBlockEntity.tick()V: 3x isLoaded guard + null check on connectionStats.get(conn)
    static int patchChainConveyor(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (callsHelper(mn, "getLoadedBlockEntity")) return 0;
        int replaced = 0;
        List<AbstractInsnNode> offsetCalls = new ArrayList<>();
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS) && mi.name.equals("offset") && mi.desc.equals("(" + "L" + VEC3I + ";)L" + BLOCK_POS + ";")) {
                AbstractInsnNode n1 = nextReal(i);
                if (n1 instanceof MethodInsnNode mi2 && mi2.owner.equals(LEVEL) && mi2.name.equals("getBlockEntity")) {
                    offsetCalls.add(i);
                }
            }
        }
        if (offsetCalls.isEmpty()) {
            throw new IllegalStateException("ChainConveyorBE expected offset+getBlockEntity calls, got 0");
        }
        if (offsetCalls.size() < 3) {
            throw new IllegalStateException("ChainConveyorBE expected >=3 offset+getBlockEntity, got " + offsetCalls.size());
        }
        for (AbstractInsnNode off : offsetCalls) {
            AbstractInsnNode getBe = nextReal(off);
            mn.instructions.remove(off);
            mn.instructions.set(getBe, new MethodInsnNode(Opcodes.INVOKESTATIC, H, "getLoadedBlockEntity",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            replaced++;
        }
        // Null-guard connectionStats.get(conn).tangentAngle in loopingPackages exit loop
        boolean statsGuarded = false;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                && fi.owner.endsWith("ChainConveyorBlockEntity$ConnectionStats") && fi.name.equals("tangentAngle")) {
                AbstractInsnNode p1 = prevReal(i);
                AbstractInsnNode p2 = p1 == null ? null : prevReal(p1);
                if (p1 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && p2 instanceof MethodInsnNode mi && mi.name.equals("get")) {
                    // Find the continue target label of the preceding loop (jump target right before connectionStats read)
                    AbstractInsnNode scan = p2;
                    while (scan != null && !(scan instanceof FieldInsnNode f2 && f2.name.equals("connectionStats"))) {
                        scan = scan.getPrevious();
                    }
                    // Find previous JumpInsnNode targeting the loop header (goto 1279)
                    LabelNode contLabel = null;
                    for (AbstractInsnNode back = scan; back != null; back = back.getPrevious()) {
                        if (back instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                            contLabel = ji.label;
                            break;
                        }
                    }
                    if (contLabel == null) throw new IllegalStateException("ChainConveyorBE could not find continue label");
                    LabelNode okLabel = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new InsnNode(Opcodes.DUP));
                    guard.add(new JumpInsnNode(Opcodes.IFNONNULL, okLabel));
                    guard.add(new InsnNode(Opcodes.POP));
                    guard.add(new JumpInsnNode(Opcodes.GOTO, contLabel));
                    guard.add(okLabel);
                    guard.add(fNew(new Object[] {
                        cn.name, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER,
                        "java/util/Iterator",
                        "com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorPackage",
                        Opcodes.FLOAT, Opcodes.FLOAT, "java/util/Iterator", BLOCK_POS
                    }, new Object[] {"com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorBlockEntity$ConnectionStats"}));
                    mn.instructions.insertBefore(i, guard);
                    statsGuarded = true;
                    break;
                }
            }
        }
        if (replaced < 3 || !statsGuarded) {
            throw new IllegalStateException("ChainConveyorBE partial: replaced=" + replaced + " statsGuarded=" + statsGuarded);
        }
        return 1;
    }

    // 5. KineticNetwork.calculateCapacity()F & calculateStress()F
    static int patchKineticNetwork(ClassNode cn) {
        int changed = 0;
        for (String[] spec : new String[][] {
            {"calculateCapacity", "()F", "getActualCapacityOf"},
            {"calculateStress", "()F", "getActualStressOf"}
        }) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            if (callsHelper(mn, "checkLoadedBeStatus")) continue;
            // Rebuild cleanly with explicit F_NEW frames!
            String mapField = spec[0].equals("calculateCapacity") ? "sources" : "members";
            String unloadedField = spec[0].equals("calculateCapacity") ? "unloadedCapacity" : "unloadedStress";
            LabelNode lLoop = new LabelNode();
            LabelNode lNotUnloaded = new LabelNode();
            LabelNode lAccum = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loopLocals = {cn.name, Opcodes.FLOAT, "java/util/Iterator"};
            Object[] bodyLocals = {cn.name, Opcodes.FLOAT, "java/util/Iterator", KINETIC_BE};
            Object[] bodyIntLocals = {cn.name, Opcodes.FLOAT, "java/util/Iterator", KINETIC_BE, Opcodes.INTEGER};
            InsnList il = new InsnList();
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(fNew(loopLocals, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, KINETIC_BE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "checkLoadedBeStatus", "(L" + KINETIC_BE + ";)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop)); // 0 = unloaded, keep and skip
            il.add(lNotUnloaded);
            il.add(fNew(bodyIntLocals, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAccum)); // 2 = matches
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lAccum);
            il.add(fNew(bodyLocals, new Object[0]));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, spec[2], "(L" + KINETIC_BE + ";)F", false));
            il.add(new InsnNode(Opcodes.FADD));
            il.add(new VarInsnNode(Opcodes.FSTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(loopLocals, new Object[0]));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, unloadedField, "F"));
            il.add(new InsnNode(Opcodes.FADD));
            il.add(new InsnNode(Opcodes.FRETURN));
            replaceBody(mn, il);
            changed++;
        }
        return changed > 0 ? 1 : 0;
    }

    // 6. ThresholdSwitchBlockEntity.updateCurrentLevel()V: zero-stream COMPAT lookup + safeRatio div0 guard
    static int patchThresholdSwitch(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateCurrentLevel", "()V");
        if (callsHelper(mn, "getThresholdSlotSpace") && callsHelper(mn, "safeRatio")) return 0;
        boolean didCompat = false, didRatio = false;
        // Replace COMPAT.stream()...Long.longValue() -> getThresholdSlotSpace(COMPAT, be, handler, slot, stack)
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("COMPAT")) {
                start = i;
            }
            if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Long") && mi.name.equals("longValue")) {
                end = i;
                break;
            }
        }
        if (start != null && end != null) {
            InsnList repl = new InsnList();
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COMPAT", "Ljava/util/List;"));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 8));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 9));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "getThresholdSlotSpace",
                "(Ljava/util/List;L" + BLOCK_ENTITY + ";L" + RES_HANDLER + ";IL" + ITEM_STACK + ";)J", false));
            AbstractInsnNode cur = start;
            AbstractInsnNode after = end.getNext();
            while (cur != after) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                cur = nx;
            }
            mn.instructions.insertBefore(after, repl);
            didCompat = true;
        }
        // Replace (currentLevel - currentMinLevel) / (currentMaxLevel - currentMinLevel) with safeRatio(...)
        AbstractInsnNode rStart = null, rEnd = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof InsnNode in && in.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode p = prevReal(i);
                if (p != null && p.getOpcode() == Opcodes.I2F) {
                    // walk back to first ALOAD 0 before currentLevel
                    AbstractInsnNode s = p;
                    int aload0s = 0;
                    while (s != null) {
                        if (s instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                            aload0s++;
                            if (aload0s == 4) { rStart = s; break; }
                        }
                        s = s.getPrevious();
                    }
                    rEnd = i;
                    break;
                }
            }
        }
        if (rStart != null && rEnd != null) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentLevel", "I"));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentMinLevel", "I"));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentMaxLevel", "I"));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "safeRatio", "(III)F", false));
            AbstractInsnNode cur = rStart;
            AbstractInsnNode after = rEnd.getNext();
            while (cur != after) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                cur = nx;
            }
            mn.instructions.insertBefore(after, repl);
            didRatio = true;
        }
        if (!didCompat || !didRatio) {
            throw new IllegalStateException("ThresholdSwitchBE unexpected: compat=" + didCompat + " ratio=" + didRatio);
        }
        return 1;
    }

    // 7. BeltBlockEntity.tick()V: if (passengers.isEmpty()) return; before new ArrayList()
    static int patchBelt(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("isEmpty")) {
                return 0;
            }
        }
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "passengers", "Ljava/util/Map;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(fNew(new Object[] {cn.name}, new Object[0]));
                dropExistingFrameAt(mn, i);
                mn.instructions.insertBefore(i, guard);
                return 1;
            }
        }
        throw new IllegalStateException("BeltBlockEntity.tick new ArrayList not found");
    }

    // 8. MountedStorageManager.tick()V: fast-exit when syncedItems & syncedFluids are empty
    static int patchMountedStorage(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lcom/simibubi/create/content/contraptions/AbstractContraptionEntity;)V");
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("com/google/common/collect/ImmutableMap") && mi.name.equals("isEmpty")) {
                return 0;
            }
        }
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "syncedItems", "Lcom/google/common/collect/ImmutableMap;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/ImmutableMap", "isEmpty", "()Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "syncedFluids", "Lcom/google/common/collect/ImmutableMap;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/ImmutableMap", "isEmpty", "()Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(fNew(new Object[] {cn.name, "com/simibubi/create/content/contraptions/AbstractContraptionEntity"}, new Object[0]));
                dropExistingFrameAt(mn, i);
                mn.instructions.insertBefore(i, guard);
                return 1;
            }
        }
        throw new IllegalStateException("MountedStorageManager.tick new HashMap not found");
    }

    // 9. AirCurrent.findEntities()V
    static int patchAirCurrent(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findEntities", "()V");
        if (callsHelper(mn, "findAirEntities")) return 0;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "source", "Lcom/simibubi/create/content/kinetics/fan/IAirCurrentSource;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/simibubi/create/content/kinetics/fan/IAirCurrentSource", "getAirCurrentWorld", "()L" + LEVEL + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "maxDistance", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bounds", "L" + AABB + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "findAirEntities", "(L" + LEVEL + ";FL" + AABB + ";)Ljava/util/List;", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "caughtEntities", "Ljava/util/List;"));
        il.add(new InsnNode(Opcodes.RETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 10. CrushingWheelControllerBlockEntity.tick()V: replace new AABB(worldPosition).inflate(0.5).intersects(bb)
    static int patchCrushingWheel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (callsHelper(mn, "intersectsInflatedBlock")) return 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(AABB) && mi.name.equals("intersects")) {
                AbstractInsnNode p1 = prevReal(i); // inflate
                AbstractInsnNode p2 = p1 == null ? null : prevReal(p1); // ldc 0.5
                AbstractInsnNode p3 = p2 == null ? null : prevReal(p2); // <init>
                AbstractInsnNode p4 = p3 == null ? null : prevReal(p3); // getfield worldPosition
                AbstractInsnNode p5 = p4 == null ? null : prevReal(p4); // aload 0
                AbstractInsnNode p6 = p5 == null ? null : prevReal(p5); // dup
                AbstractInsnNode p7 = p6 == null ? null : prevReal(p6); // new AABB
                if (p1 instanceof MethodInsnNode mInf && mInf.name.equals("inflate") && p7 instanceof TypeInsnNode tNew && tNew.desc.equals(AABB)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "L" + BLOCK_POS + ";"));
                    repl.add(new LdcInsnNode(0.5d));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "intersectsInflatedBlock",
                        "(L" + AABB + ";L" + BLOCK_POS + ";D)Z", false));
                    AbstractInsnNode cur = p7;
                    AbstractInsnNode after = i.getNext();
                    while (cur != after) {
                        AbstractInsnNode nx = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nx;
                    }
                    mn.instructions.insertBefore(after, repl);
                    return 1;
                }
            }
        }
        throw new IllegalStateException("CrushingWheelControllerBE AABB.inflate.intersects pattern not found");
    }

    // 11. ControlsServerHandler.tick(LevelAccessor)V
    static int patchControlsServer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/LevelAccessor;)V");
        if (callsHelper(mn, "collectKeyCodes")) return 0;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection") && mi.name.equals("stream")) {
                start = i;
            }
            if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) {
                end = i;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("ControlsServerHandler stream not found");
        AbstractInsnNode cur = start;
        AbstractInsnNode after = end.getNext();
        while (cur != after) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.insertBefore(after, new MethodInsnNode(Opcodes.INVOKESTATIC, H, "collectKeyCodes", "(Ljava/util/Collection;)Ljava/util/List;", false));
        return 1;
    }

    // 12. FactoryPanelBehaviour.tickRequests()V
    static int patchFactoryPanel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tickRequests", "()V");
        if (callsHelper(mn, "toSingleBigStacks")) return 0;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                start = i;
            }
            if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) {
                end = i;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("FactoryPanelBehaviour stream not found");
        AbstractInsnNode cur = start;
        AbstractInsnNode after = end.getNext();
        while (cur != after) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.insertBefore(after, new MethodInsnNode(Opcodes.INVOKESTATIC, H, "toSingleBigStacks", "(Ljava/util/List;)Ljava/util/List;", false));
        return 1;
    }

    // 13. SawBlockEntity.getRecipes()List
    static int patchSaw(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getRecipes", "()Ljava/util/List;");
        if (callsHelper(mn, "filterSawRecipes")) return 0;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                AbstractInsnNode n1 = nextReal(i);
                if (n1 instanceof MethodInsnNode mi && mi.name.equals("stream")) {
                    start = i;
                }
            }
            if (start != null && i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/List")) {
                end = i;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("SawBlockEntity.getRecipes stream not found");
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filtering", "L" + FILTER_BEH + ";"));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inventory", "Lcom/simibubi/create/content/processing/recipe/ProcessingInventory;"));
        repl.add(new InsnNode(Opcodes.ICONST_0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/simibubi/create/content/processing/recipe/ProcessingInventory", "getStackInSlot", "(I)L" + ITEM_STACK + ";", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "filterSawRecipes", "(Ljava/util/List;L" + FILTER_BEH + ";L" + ITEM_STACK + ";)Ljava/util/List;", false));
        AbstractInsnNode cur = start;
        AbstractInsnNode after = end.getNext();
        while (cur != after) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.insertBefore(after, repl);
        return 1;
    }

    // 14. GaugeVisual.updateLight(F)V
    static int patchGaugeVisual(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateLight", "(F)V");
        if (callsHelper(mn, "flattenGaugeFaces")) return 0;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/simibubi/create/content/kinetics/base/ShaftVisual", "updateLight", "(F)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "faces", "Ljava/util/ArrayList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "flattenGaugeFaces", "(Ljava/util/ArrayList;)[L" + FLAT_LIT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "relight", "([L" + FLAT_LIT + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 15. KineticBlockEntity.addPropagationLocations
    static int patchKineticBE(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCK_STATE + ";Ljava/util/List;)Ljava/util/List;");
        if (callsHelper(mn, "addDiagonalPropagation")) return 0;
        LabelNode lCont = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "canPropagateDiagonally",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCK_STATE + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCont);
        il.add(fNew(new Object[] {cn.name, "com/simibubi/create/content/kinetics/base/IRotate", BLOCK_STATE, "java/util/List"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "L" + BLOCK_POS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/simibubi/create/content/kinetics/base/IRotate", "getRotationAxis",
            "(L" + BLOCK_STATE + ";)L" + AXIS + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "addDiagonalPropagation",
            "(L" + BLOCK_POS + ";L" + AXIS + ";Ljava/util/List;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 16. SimpleKineticBlockEntity.addPropagationLocations
    static int patchSimpleKineticBE(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCK_STATE + ";Ljava/util/List;)Ljava/util/List;");
        if (callsHelper(mn, "addLargeCogPropagation")) return 0;
        LabelNode lCont = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/simibubi/create/content/kinetics/simpleRelays/ICogWheel", "isLargeCog",
            "(L" + BLOCK_STATE + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, KINETIC_BE, "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCK_STATE + ";Ljava/util/List;)Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCont);
        il.add(fNew(new Object[] {cn.name, "com/simibubi/create/content/kinetics/base/IRotate", BLOCK_STATE, "java/util/List"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "L" + BLOCK_POS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "addLargeCogPropagation",
            "(L" + BLOCK_POS + ";Ljava/util/List;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 17. FluidManipulationBehaviour.scheduleUpdatesInAffectedArea()V
    static int patchFluidManip(ClassNode cn) {
        MethodNode mn = findMethod(cn, "scheduleUpdatesInAffectedArea", "()V");
        if (callsHelper(mn, "scheduleFluidUpdates")) return 0;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorld", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "affectedArea", "L" + BBOX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "scheduleFluidUpdates", "(L" + LEVEL + ";L" + BBOX + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 18. ContraptionCollider.getPotentiallyCollidedShapes
    static int patchContraptionCollider(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getPotentiallyCollidedShapes",
            "(L" + LEVEL + ";L" + CONTRAPTION + ";L" + AABB + ";L" + DLINE_CONS + ";)V");
        if (callsHelper(mn, "getPotentiallyCollidedShapes")) return 0;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "getPotentiallyCollidedShapes",
            "(L" + LEVEL + ";L" + CONTRAPTION + ";L" + AABB + ";L" + DLINE_CONS + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 19. SlidingDoorRenderer.renderSafe: cache DoubleBlockHalf.values()
    static int patchSlidingDoorRenderer(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("renderSafe")) continue;
            if (getsHelperField(mn, "DOUBLE_BLOCK_HALVES")) continue;
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof MethodInsnNode mi && mi.owner.equals(DOUBLE_HALF) && mi.name.equals("values")) {
                    mn.instructions.set(i, new FieldInsnNode(Opcodes.GETSTATIC, H, "DOUBLE_BLOCK_HALVES", "[L" + DOUBLE_HALF + ";"));
                    changed++;
                }
            }
        }
        return changed > 0 ? 1 : 0;
    }

    // 20. BasinRenderer.renderSafe: avoid new CreateItemStackHandler() & defer outPos when empty
    static int patchBasinRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderSafe",
            "(Lcom/simibubi/create/content/processing/basin/BasinBlockEntity;FLcom/mojang/blaze3d/vertex/PoseStack;Lcom/simibubi/create/foundation/render/MultiBufferSource;II)V");
        boolean hasNullSkip = false, hasEmptySkip = false;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.name.equals("visualizedOutputItems")) {
                AbstractInsnNode n1 = nextReal(i);
                if (n1 instanceof MethodInsnNode mi && mi.name.equals("isEmpty")) hasEmptySkip = true;
            }
        }
        // Check if new CreateItemStackHandler still exists
        AbstractInsnNode newHandler = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && ti.desc.equals("com/simibubi/create/foundation/transfer/CreateItemStackHandler")) {
                newHandler = i;
                break;
            }
        }
        if (newHandler == null && hasEmptySkip) return 0;
        int changed = 0;
        if (newHandler != null) {
            // Find popPose() right before blockState read (line 418)
            AbstractInsnNode popTarget = null;
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof MethodInsnNode mi && mi.name.equals("getBlockState")
                    && mi.owner.equals("com/simibubi/create/content/processing/basin/BasinBlockEntity")) {
                    // Two insns before getBlockState is aload_1; before that is popPose
                    popTarget = prevReal(prevReal(i));
                    break;
                }
            }
            if (popTarget == null) throw new IllegalStateException("BasinRenderer popPose not found");
            AbstractInsnNode ifnn = prevReal(newHandler);
            AbstractInsnNode astore12 = nextReal(nextReal(nextReal(newHandler))); // dup, invokespecial, astore
            if (!(ifnn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL)
                || !(astore12 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE)) {
                throw new IllegalStateException("BasinRenderer itemCapability null check mismatch");
            }
            LabelNode lSkipItems = new LabelNode();
            LabelNode lNotNull = new LabelNode();
            AbstractInsnNode aload3 = prevReal(popTarget);
            mn.instructions.insertBefore(aload3, lSkipItems);
            // If itemCapability == null, init dummy locals 13 (int) and 14 (float) to match @408 frame, then jump to popPose.
            ji.setOpcode(Opcodes.IFNONNULL);
            ji.label = lNotNull;
            InsnList nullStub = new InsnList();
            nullStub.add(new InsnNode(Opcodes.ICONST_0));
            nullStub.add(new VarInsnNode(Opcodes.ISTORE, 13));
            nullStub.add(new InsnNode(Opcodes.FCONST_0));
            nullStub.add(new VarInsnNode(Opcodes.FSTORE, 14));
            nullStub.add(new JumpInsnNode(Opcodes.GOTO, lSkipItems));
            nullStub.add(lNotNull);
            nullStub.add(fNew(new Object[] {
                cn.name, "com/simibubi/create/content/processing/basin/BasinBlockEntity", Opcodes.FLOAT,
                "com/mojang/blaze3d/vertex/PoseStack", "com/simibubi/create/foundation/render/MultiBufferSource",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.FLOAT, BLOCK_POS,
                RANDOM_SRC, "net/minecraft/world/phys/Vec3", RES_HANDLER
            }, new Object[0]));
            AbstractInsnNode cur = newHandler;
            AbstractInsnNode after = astore12.getNext();
            while (cur != after) {
                AbstractInsnNode nx = cur.getNext();
                mn.instructions.remove(cur);
                cur = nx;
            }
            // Drop any existing FrameNode at `after` so lNotNull has strictly one F_NEW frame.
            AbstractInsnNode fScan = after;
            while (fScan != null && (fScan instanceof LabelNode || fScan instanceof LineNumberNode)) {
                fScan = fScan.getNext();
            }
            if (fScan instanceof FrameNode) {
                mn.instructions.remove(fScan);
            }
            mn.instructions.insertBefore(after, nullStub);
            changed++;
            hasNullSkip = true;
        }
        if (!hasEmptySkip) {
            // Right after `if (facing == DOWN) return;` insert `if (basin.visualizedOutputItems.isEmpty()) return;`
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/core/Direction") && fi.name.equals("DOWN")) {
                    AbstractInsnNode n1 = nextReal(i); // if_acmpne
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1); // return
                    if (n1 instanceof JumpInsnNode && n2 != null && n2.getOpcode() == Opcodes.RETURN) {
                        LabelNode lHasOut = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "com/simibubi/create/content/processing/basin/BasinBlockEntity",
                            "visualizedOutputItems", "Ljava/util/List;"));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        guard.add(new JumpInsnNode(Opcodes.IFEQ, lHasOut));
                        guard.add(new InsnNode(Opcodes.RETURN));
                        guard.add(lHasOut);
                        guard.add(fNew(new Object[] {
                            cn.name, "com/simibubi/create/content/processing/basin/BasinBlockEntity", Opcodes.FLOAT,
                            "com/mojang/blaze3d/vertex/PoseStack", "com/simibubi/create/foundation/render/MultiBufferSource",
                            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.FLOAT, BLOCK_POS,
                            RANDOM_SRC, "net/minecraft/world/phys/Vec3", RES_HANDLER,
                            Opcodes.INTEGER, Opcodes.FLOAT, BLOCK_STATE, "net/minecraft/core/Direction"
                        }, new Object[0]));
                        AbstractInsnNode insertAfter = n2;
                        AbstractInsnNode scan = n2.getNext();
                        while (scan != null && (scan instanceof LabelNode || scan instanceof LineNumberNode)) {
                            insertAfter = scan;
                            scan = scan.getNext();
                        }
                        if (scan instanceof FrameNode) {
                            insertAfter = scan;
                        }
                        mn.instructions.insert(insertAfter, guard);
                        changed++;
                        break;
                    }
                }
            }
        }
        if (changed == 0 && !(newHandler == null && hasEmptySkip)) {
            throw new IllegalStateException("BasinRenderer unexpected: nullSkip=" + hasNullSkip + " emptySkip=" + hasEmptySkip);
        }
        return changed > 0 ? 1 : 0;
    }

    // 21. ShadowRenderHelper.renderShadow: primitive (x,y,z) loop + single MutableBlockPos
    static int patchShadowRender(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderShadow",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/simibubi/create/foundation/render/MultiBufferSource;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/phys/Vec3;FF)V");
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(MUTABLE_POS)) {
                return 0;
            }
        }
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
        Object[] locX = {
            "com/mojang/blaze3d/vertex/PoseStack", "com/simibubi/create/foundation/render/MultiBufferSource",
            "net/minecraft/world/level/LevelReader", "net/minecraft/world/phys/Vec3", Opcodes.FLOAT, Opcodes.FLOAT,
            Opcodes.FLOAT, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "com/mojang/blaze3d/vertex/PoseStack$Pose", "com/mojang/blaze3d/vertex/VertexConsumer", MUTABLE_POS,
            Opcodes.INTEGER
        };
        Object[] locY = Arrays.copyOf(locX, 21); locY[20] = Opcodes.INTEGER;
        Object[] locZ = Arrays.copyOf(locX, 22); locZ[20] = Opcodes.INTEGER; locZ[21] = Opcodes.INTEGER;

        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new VarInsnNode(Opcodes.FSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "y", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "z", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 11));
        // minX..maxZ (slots 13..18)
        il.add(new VarInsnNode(Opcodes.DLOAD, 7)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 17));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 18));
        // pose(19), vc(20), mutable(21) — wait adjust locals: 7..12 are doubles taking 2 slots each!
        // Re-index slots carefully:
        // 0:poseStack, 1:buf, 2:level, 3:posVec, 4:opacity, 5:radius, 6:r(float)
        // 7-8:x(D), 9-10:y(D), 11-12:z(D)
        // 13:minX, 14:maxX, 15:minY, 16:maxY, 17:minZ, 18:maxZ
        // 19:pose, 20:vc, 21:mutable, 22:cx, 23:cy, 24:cz
        return patchShadowRenderExact(cn, mn);
    }

    static int patchShadowRenderExact(ClassNode cn, MethodNode mn) {
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
        // Double slots occupy 1 entry in ASM F_NEW locals array!
        Object[] locX = {
            "com/mojang/blaze3d/vertex/PoseStack", "com/simibubi/create/foundation/render/MultiBufferSource",
            "net/minecraft/world/level/LevelReader", "net/minecraft/world/phys/Vec3", Opcodes.FLOAT, Opcodes.FLOAT,
            Opcodes.FLOAT, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "com/mojang/blaze3d/vertex/PoseStack$Pose", "com/mojang/blaze3d/vertex/VertexConsumer", MUTABLE_POS,
            Opcodes.INTEGER
        };
        Object[] locY = Arrays.copyOf(locX, 21); locY[20] = Opcodes.INTEGER;
        Object[] locZ = Arrays.copyOf(locX, 22); locZ[20] = Opcodes.INTEGER; locZ[21] = Opcodes.INTEGER;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.FLOAD, 5)); il.add(new VarInsnNode(Opcodes.FSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "x", "()D", false)); il.add(new VarInsnNode(Opcodes.DSTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "y", "()D", false)); il.add(new VarInsnNode(Opcodes.DSTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "z", "()D", false)); il.add(new VarInsnNode(Opcodes.DSTORE, 11));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 17));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11)); il.add(new VarInsnNode(Opcodes.FLOAD, 6)); il.add(new InsnNode(Opcodes.F2D)); il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "last", "()Lcom/mojang/blaze3d/vertex/PoseStack$Pose;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SHADOW_LAYER", "Lnet/minecraft/client/renderer/rendertype/RenderType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/simibubi/create/foundation/render/MultiBufferSource", "getBuffer", "(Lnet/minecraft/client/renderer/rendertype/RenderType;)Lcom/mojang/blaze3d/vertex/VertexConsumer;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new VarInsnNode(Opcodes.ISTORE, 22));
        il.add(lX);
        il.add(fNew(locX, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15)); il.add(new VarInsnNode(Opcodes.ISTORE, 23));
        il.add(lY);
        il.add(fNew(locY, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 23)); il.add(new VarInsnNode(Opcodes.ILOAD, 16)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17)); il.add(new VarInsnNode(Opcodes.ISTORE, 24));
        il.add(lZ);
        il.add(fNew(locZ, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24)); il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 23));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11));
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "renderBlockShadow",
            "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;Lnet/minecraft/world/level/LevelReader;L" + BLOCK_POS + ";DDDFF)V", false));
        il.add(new IincInsnNode(24, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        il.add(lZEnd);
        il.add(fNew(locY, new Object[0]));
        il.add(new IincInsnNode(23, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));
        il.add(lYEnd);
        il.add(fNew(locX, new Object[0]));
        il.add(new IincInsnNode(22, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));
        il.add(lXEnd);
        il.add(fNew(Arrays.copyOf(locX, 19), new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        replaceBody(mn, il);
        return 1;
    }

    // 22. TreeCutter.findTree & forNeighbours
    static int patchTreeCutter(ClassNode cn) {
        MethodNode mFind = findMethod(cn, "findTree",
            "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)Lcom/simibubi/create/content/kinetics/saw/TreeCutter$Tree;");
        MethodNode mFor = findMethod(cn, "forNeighbours",
            "(L" + BLOCK_POS + ";Ljava/util/Set;Lcom/simibubi/create/content/kinetics/saw/TreeCutter$SearchDirection;Ljava/util/function/Consumer;)V");
        if (callsHelper(mFind, "addTreeSeedNeighbours") && callsHelper(mFor, "forTreeNeighbours")) return 0;
        int changed = 0;
        if (!callsHelper(mFind, "addTreeSeedNeighbours")) {
            AbstractInsnNode start = null, end = null;
            for (AbstractInsnNode i = mFind.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    AbstractInsnNode n1 = nextReal(i);
                    if (n1 != null && n1.getOpcode() == Opcodes.ICONST_M1) {
                        start = i;
                    }
                }
                if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("forEach")) {
                    end = i;
                    break;
                }
            }
            if (start == null || end == null) throw new IllegalStateException("TreeCutter.findTree seed stream not found");
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "addTreeSeedNeighbours", "(L" + BLOCK_POS + ";Ljava/util/List;)V", false));
            AbstractInsnNode cur = start;
            AbstractInsnNode after = end.getNext();
            while (cur != after) {
                AbstractInsnNode nx = cur.getNext();
                mFind.instructions.remove(cur);
                cur = nx;
            }
            mFind.instructions.insertBefore(after, repl);
            changed++;
        }
        if (!callsHelper(mFor, "forTreeNeighbours")) {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/simibubi/create/content/kinetics/saw/TreeCutter$SearchDirection", "minY", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/simibubi/create/content/kinetics/saw/TreeCutter$SearchDirection", "maxY", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, H, "forTreeNeighbours",
                "(L" + BLOCK_POS + ";Ljava/util/Set;IILjava/util/function/Consumer;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            replaceBody(mFor, il);
            changed++;
        }
        return changed > 0 ? 1 : 0;
    }

    // --- Synthesized helper class with explicit F_NEW frames ---
    static ClassNode buildHelper() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, H, null, "java/lang/Object", null);
        cn.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DOUBLE_BLOCK_HALVES", "[L" + DOUBLE_HALF + ";", null, null).visitEnd();

        // <clinit>
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DOUBLE_HALF, "values", "()[L" + DOUBLE_HALF + ";", false));
            mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, H, "DOUBLE_BLOCK_HALVES", "[L" + DOUBLE_HALF + ";"));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // getLoadedBlockEntity(Level, BlockPos, BlockPos) -> BlockEntity
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getLoadedBlockEntity",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", null, null);
            LabelNode lRetNull = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "offset", "(L" + VEC3I + ";)L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lRetNull);
            il.add(fNew(new Object[] {LEVEL, BLOCK_POS, BLOCK_POS}, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // checkLoadedBeStatus(KineticBlockEntity) -> int (0=unloaded/null, 1=stale, 2=matches)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "checkLoadedBeStatus",
                "(L" + KINETIC_BE + ";)I", null, null);
            LabelNode lUnloaded = new LabelNode(), lStale = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KINETIC_BE, "getLevel", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KINETIC_BE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lStale));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lStale);
            il.add(fNew(new Object[] {KINETIC_BE, LEVEL, BLOCK_POS}, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lUnloaded);
            il.add(fNew(new Object[] {KINETIC_BE, LEVEL}, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // getThresholdSlotSpace(List compatList, BlockEntity be, ResourceHandler handler, int slot, ItemStack stack) -> long
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getThresholdSlotSpace",
                "(Ljava/util/List;L" + BLOCK_ENTITY + ";L" + RES_HANDLER + ";IL" + ITEM_STACK + ";)J", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lFallback = new LabelNode();
            Object[] loc = {"java/util/List", BLOCK_ENTITY, RES_HANDLER, Opcodes.INTEGER, ITEM_STACK, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lLoop);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, TS_COMPAT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TS_COMPAT, "isFromThisMod", "(L" + BLOCK_ENTITY + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TS_COMPAT, "getSpaceInSlot", "(L" + RES_HANDLER + ";I)J", true));
            il.add(new InsnNode(Opcodes.LRETURN));
            il.add(lNext);
            il.add(fNew(loc, new Object[0]));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lFallback);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPS, "MAX_STACK_SIZE", "L" + COMP_TYPE + ";"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getOrDefault", "(L" + COMP_TYPE + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRANSFER_HELPER, "getSlotLimit", "(L" + RES_HANDLER + ";I)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LRETURN));
            cn.methods.add(mn);
        }

        // safeRatio(int current, int min, int max) -> float
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "safeRatio", "(III)F", null, null);
            LabelNode lOk = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFGT, lOk));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new InsnNode(Opcodes.FRETURN));
            il.add(lOk);
            il.add(fNew(new Object[] {Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new InsnNode(Opcodes.FDIV));
            il.add(new InsnNode(Opcodes.FRETURN));
            cn.methods.add(mn);
        }

        // intersectsInflatedBlock(AABB bb, BlockPos pos, double inflate) -> boolean
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "intersectsInflatedBlock",
                "(L" + AABB + ";L" + BLOCK_POS + ";D)Z", null, null);
            LabelNode lFalse = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false)); il.add(new InsnNode(Opcodes.I2D)); il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false)); il.add(new InsnNode(Opcodes.I2D)); il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false)); il.add(new InsnNode(Opcodes.I2D)); il.add(new VarInsnNode(Opcodes.DSTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new InsnNode(Opcodes.DCONST_1)); il.add(new InsnNode(Opcodes.DADD)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DADD)); il.add(new InsnNode(Opcodes.DCMPG)); il.add(new JumpInsnNode(Opcodes.IFGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DSUB)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new InsnNode(Opcodes.DCONST_1)); il.add(new InsnNode(Opcodes.DADD)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DADD)); il.add(new InsnNode(Opcodes.DCMPG)); il.add(new JumpInsnNode(Opcodes.IFGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DSUB)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 8)); il.add(new InsnNode(Opcodes.DCONST_1)); il.add(new InsnNode(Opcodes.DADD)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DADD)); il.add(new InsnNode(Opcodes.DCMPG)); il.add(new JumpInsnNode(Opcodes.IFGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D")); il.add(new VarInsnNode(Opcodes.DLOAD, 8)); il.add(new VarInsnNode(Opcodes.DLOAD, 2)); il.add(new InsnNode(Opcodes.DSUB)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[] {AABB, BLOCK_POS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // findAirEntities(Level, float maxDistance, AABB bounds) -> List
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "findAirEntities",
                "(L" + LEVEL + ";FL" + AABB + ";)Ljava/util/List;", null, null);
            LabelNode lQuery = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lQuery));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new LdcInsnNode(0.25f));
            il.add(new InsnNode(Opcodes.FCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lQuery));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lQuery);
            il.add(fNew(new Object[] {LEVEL, Opcodes.FLOAT, AABB}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            LabelNode lEmpty = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntities", "(Lnet/minecraft/world/entity/Entity;L" + AABB + ";)Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(fNew(new Object[] {LEVEL, Opcodes.FLOAT, AABB}, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // collectKeyCodes(Collection keys) -> List
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "collectKeyCodes",
                "(Ljava/util/Collection;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = {"java/util/Collection", "java/util/ArrayList", "java/util/Iterator"};
            InsnList il = mn.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PAIR));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAIR, "getSecond", "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // toSingleBigStacks(List stacks) -> List
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "toSingleBigStacks",
                "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = {"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lLoop);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, BIG_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BIG_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // filterSawRecipes(List recipes, FilteringBehaviour filtering, ItemStack input) -> List
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "filterSawRecipes",
                "(Ljava/util/List;L" + FILTER_BEH + ";L" + ITEM_STACK + ";)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            Object[] loc = {"java/util/List", FILTER_BEH, ITEM_STACK, "java/util/ArrayList",
                "java/util/function/Predicate", "java/util/function/Predicate", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RECIPE_CONDS, "outputMatchesFilter", "(L" + FILTER_BEH + ";)Ljava/util/function/Predicate;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RECIPE_CONDS, "firstIngredientMatches", "(L" + ITEM_STACK + ";)Ljava/util/function/Predicate;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(lLoop);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ALL_RECIPES, "shouldIgnoreInAutomation", "(L" + RECIPE_HOLDER + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lNext);
            il.add(fNew(loc, new Object[0]));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // flattenGaugeFaces(ArrayList faces) -> FlatLit[]
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "flattenGaugeFaces",
                "(Ljava/util/ArrayList;)[L" + FLAT_LIT + ";", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = {"java/util/ArrayList", Opcodes.INTEGER, "[L" + FLAT_LIT + ";", Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, FLAT_LIT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, COUPLE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COUPLE, "getFirst", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLAT_LIT));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COUPLE, "getSecond", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLAT_LIT));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // addDiagonalPropagation(BlockPos origin, Axis axis, List out)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "addDiagonalPropagation",
                "(L" + BLOCK_POS + ";L" + AXIS + ";Ljava/util/List;)V", null, null);
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZNext = new LabelNode(), lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locX = {BLOCK_POS, AXIS, "java/util/List", Opcodes.INTEGER};
            Object[] locY = {BLOCK_POS, AXIS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locZ = {BLOCK_POS, AXIS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AXIS, "choose", "(III)I", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.IMUL)); il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.IMUL)); il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "offset", "(III)L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lZNext); il.add(fNew(locZ, new Object[0]));
            il.add(new IincInsnNode(5, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(4, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(3, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(new Object[] {BLOCK_POS, AXIS, "java/util/List"}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // addLargeCogPropagation(BlockPos origin, List out)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "addLargeCogPropagation",
                "(L" + BLOCK_POS + ";Ljava/util/List;)V", null, null);
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZNext = new LabelNode(), lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locX = {BLOCK_POS, "java/util/List", Opcodes.INTEGER};
            Object[] locY = {BLOCK_POS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locZ = {BLOCK_POS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.IMUL)); il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.IMUL)); il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "offset", "(III)L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lZNext); il.add(fNew(locZ, new Object[0]));
            il.add(new IincInsnNode(4, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(3, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(2, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(new Object[] {BLOCK_POS, "java/util/List"}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // scheduleFluidUpdates(Level, BoundingBox)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "scheduleFluidUpdates",
                "(L" + LEVEL + ";L" + BBOX + ";)V", null, null);
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZNext = new LabelNode(), lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locBase = {LEVEL, BBOX, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS};
            Object[] locX = Arrays.copyOf(locBase, 10); locX[9] = Opcodes.INTEGER;
            Object[] locY = Arrays.copyOf(locBase, 11); locY[9] = Opcodes.INTEGER; locY[10] = Opcodes.INTEGER;
            Object[] locZ = Arrays.copyOf(locBase, 12); locZ[9] = Opcodes.INTEGER; locZ[10] = Opcodes.INTEGER; locZ[11] = Opcodes.INTEGER;
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minX", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxX", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minY", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxY", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minZ", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxZ", "()I", false)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS)); il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getFluidState", "(L" + BLOCK_POS + ";)L" + FLUID_STATE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "getType", "()L" + FLUID + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getRandom", "()L" + RANDOM_SRC + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM_SRC, "nextInt", "(I)I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "scheduleTick", "(L" + BLOCK_POS + ";L" + FLUID + ";I)V", false));
            il.add(lZNext); il.add(fNew(locZ, new Object[0]));
            il.add(new IincInsnNode(11, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(10, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(9, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(locBase, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // getPotentiallyCollidedShapes(Level, Contraption, AABB, Shapes.DoubleLineConsumer)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getPotentiallyCollidedShapes",
                "(L" + LEVEL + ";L" + CONTRAPTION + ";L" + AABB + ";L" + DLINE_CONS + ";)V", null, null);
            LabelNode l1 = new LabelNode(), l2 = new LabelNode(), l3 = new LabelNode(), l4 = new LabelNode();
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZNext = new LabelNode(), lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locBase = {LEVEL, CONTRAPTION, AABB, DLINE_CONS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/util/Map", MUTABLE_POS};
            // Double slots: 4-5=ySize, 6-7=xSize, 8-9=d1, 10-11=d2, 12=inflated, 13..18=minX..maxZ, 19=blocks, 20=cursor, 21=x, 22=y, 23=z
            Object[] locX = Arrays.copyOf(locBase, 18); locX[17] = Opcodes.INTEGER;
            Object[] locY = Arrays.copyOf(locBase, 19); locY[17] = Opcodes.INTEGER; locY[18] = Opcodes.INTEGER;
            Object[] locZ = Arrays.copyOf(locBase, 20); locZ[17] = Opcodes.INTEGER; locZ[18] = Opcodes.INTEGER; locZ[19] = Opcodes.INTEGER;
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getYsize", "()D", false)); il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getXsize", "()D", false)); il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            // d1 = (ySize > xSize && xSize != 0) ? ySize / xSize : 1.0
            il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFLE, l1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new InsnNode(Opcodes.DCONST_0)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFEQ, l1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new InsnNode(Opcodes.DDIV)); il.add(new JumpInsnNode(Opcodes.GOTO, l2));
            il.add(l1); il.add(fNew(new Object[] {LEVEL, CONTRAPTION, AABB, DLINE_CONS, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[0]));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(l2); il.add(fNew(new Object[] {LEVEL, CONTRAPTION, AABB, DLINE_CONS, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[] {Opcodes.DOUBLE}));
            il.add(new VarInsnNode(Opcodes.DSTORE, 8));
            // d2 = (xSize > ySize && ySize != 0) ? xSize / ySize : 1.0
            il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFLE, l3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new InsnNode(Opcodes.DCONST_0)); il.add(new InsnNode(Opcodes.DCMPL)); il.add(new JumpInsnNode(Opcodes.IFEQ, l3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6)); il.add(new VarInsnNode(Opcodes.DLOAD, 4)); il.add(new InsnNode(Opcodes.DDIV)); il.add(new JumpInsnNode(Opcodes.GOTO, l4));
            il.add(l3); il.add(fNew(new Object[] {LEVEL, CONTRAPTION, AABB, DLINE_CONS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[0]));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(l4); il.add(fNew(new Object[] {LEVEL, CONTRAPTION, AABB, DLINE_CONS, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[] {Opcodes.DOUBLE}));
            il.add(new VarInsnNode(Opcodes.DSTORE, 10));
            // inflated = bb.inflate(0.5).inflate(d1, d2, d1)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new LdcInsnNode(0.5d));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8)); il.add(new VarInsnNode(Opcodes.DLOAD, 10)); il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            // minX..maxZ via Mth.floor (matches BlockPos.containing)
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D")); il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTRAPTION, "getBlocks", "()Ljava/util/Map;", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS)); il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 20));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new VarInsnNode(Opcodes.ISTORE, 21));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 21)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15)); il.add(new VarInsnNode(Opcodes.ISTORE, 22));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 22)); il.add(new VarInsnNode(Opcodes.ILOAD, 16)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17)); il.add(new VarInsnNode(Opcodes.ISTORE, 23));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 23)); il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new VarInsnNode(Opcodes.ILOAD, 21)); il.add(new VarInsnNode(Opcodes.ILOAD, 22)); il.add(new VarInsnNode(Opcodes.ILOAD, 23));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, STRUCT_INFO));
            il.add(new VarInsnNode(Opcodes.ASTORE, 24));
            il.add(new VarInsnNode(Opcodes.ALOAD, 24)); il.add(new JumpInsnNode(Opcodes.IFNULL, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTRAPTION, "isHiddenInPortal", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 24)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRUCT_INFO, "pos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 25));
            il.add(new VarInsnNode(Opcodes.ALOAD, 24)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRUCT_INFO, "state", "()L" + BLOCK_STATE + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getCollisionShape", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)L" + VOXEL_SHAPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false)); il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false)); il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false)); il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "move", "(DDD)L" + VOXEL_SHAPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 26));
            il.add(new VarInsnNode(Opcodes.ALOAD, 26)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 26)); il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "forAllBoxes", "(L" + DLINE_CONS + ";)V", false));
            il.add(lZNext); il.add(fNew(locZ, new Object[0]));
            il.add(new IincInsnNode(23, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(22, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(21, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(locBase, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // addTreeSeedNeighbours(BlockPos origin, List out)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "addTreeSeedNeighbours",
                "(L" + BLOCK_POS + ";Ljava/util/List;)V", null, null);
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locX = {BLOCK_POS, "java/util/List", Opcodes.INTEGER};
            Object[] locY = {BLOCK_POS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locZ = {BLOCK_POS, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = mn.instructions;
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "offset", "(III)L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(4, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(3, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(2, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(new Object[] {BLOCK_POS, "java/util/List"}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // forTreeNeighbours(BlockPos origin, Set visited, int minY, int maxY, Consumer consumer)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "forTreeNeighbours",
                "(L" + BLOCK_POS + ";Ljava/util/Set;IILjava/util/function/Consumer;)V", null, null);
            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode lZNext = new LabelNode(), lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
            Object[] locBase = {BLOCK_POS, "java/util/Set", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/function/Consumer",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS};
            Object[] locX = Arrays.copyOf(locBase, 10); locX[9] = Opcodes.INTEGER;
            Object[] locY = Arrays.copyOf(locBase, 11); locY[9] = Opcodes.INTEGER; locY[10] = Opcodes.INTEGER;
            Object[] locZ = Arrays.copyOf(locBase, 12); locZ[9] = Opcodes.INTEGER; locZ[10] = Opcodes.INTEGER; locZ[11] = Opcodes.INTEGER;
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS)); il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(lX); il.add(fNew(locX, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(lY); il.add(fNew(locY, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.IADD)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(lZ); il.add(fNew(locZ, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
            il.add(lZNext); il.add(fNew(locZ, new Object[0]));
            il.add(new IincInsnNode(11, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
            il.add(lZEnd); il.add(fNew(locY, new Object[0]));
            il.add(new IincInsnNode(10, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
            il.add(lYEnd); il.add(fNew(locX, new Object[0]));
            il.add(new IincInsnNode(9, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
            il.add(lXEnd); il.add(fNew(locBase, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        cn.visitEnd();
        return cn;
    }
}
"""


def _compile_patcher(work_dir: Path, asm_cp: str) -> Path:
    src = work_dir / "PatchCreateTechAudit1.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], cwd=str(work_dir), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return work_dir


def _run_java_patcher(work_dir: Path, asm_cp: str, mode: str, jar_path: Path, out_dir: Path | None = None) -> tuple[int, str]:
    java = find_java_tool("java")
    cmd = [java, "-cp", f"{asm_cp}{os.pathsep}{work_dir}", "PatchCreateTechAudit1", mode, str(jar_path)]
    if out_dir is not None:
        cmd.append(str(out_dir))
    res = subprocess.run(cmd, capture_output=True, text=True)
    out = (res.stdout + res.stderr).strip()
    return res.returncode, out


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def check_jar(jar_path: Path, work_dir: Path, asm_cp: str) -> tuple[int, str]:
    return _run_java_patcher(work_dir, asm_cp, "check", jar_path)


def _rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                seen.add(name)
                if name in replacements:
                    data = replacements[name]
                    out_info = zipfile.ZipInfo(name, date_time=(2026, 12, 23, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                else:
                    data = zin.read(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = (
                        zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    )
                zout.writestr(out_info, data)
            for name in sorted(replacements):
                if name not in seen:
                    out_info = zipfile.ZipInfo(name, date_time=(2026, 12, 23, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, replacements[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def apply_jar(jar_path: Path, work_dir: Path, asm_cp: str) -> tuple[int, str]:
    out_dir = work_dir / f"out_{jar_path.stem}_{os.getpid()}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    rc, msg = _run_java_patcher(work_dir, asm_cp, "apply", jar_path, out_dir)
    if rc != 0:
        return rc, msg
    if msg.startswith("ALREADY_PATCHED"):
        return 0, msg
    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()
    if not replacements:
        return 0, msg
    _rewrite_jar_with_additions(jar_path, replacements)
    verify_zip_integrity(jar_path)
    bad_jij = _check_jij(jar_path)
    if bad_jij != 0:
        raise RuntimeError(f"ZIP_STORED violated on {bad_jij} jarjar entries")
    shutil.rmtree(out_dir, ignore_errors=True)
    return 0, msg


def run_self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_audit1_") as td:
        tmp = Path(td)
        _compile_patcher(tmp, asm_cp)

        j1 = tmp / "copy1.jar"
        j2 = tmp / "copy2.jar"
        jneg = tmp / "neg.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        r0, m0 = check_jar(j1, tmp, asm_cp)
        r1, m1 = apply_jar(j1, tmp, asm_cp)
        h1 = sha256_file(j1)
        rc_chk, m_chk = check_jar(j1, tmp, asm_cp)
        r2, m2 = apply_jar(j1, tmp, asm_cp)
        h2 = sha256_file(j1)

        rdet, mdet = apply_jar(j2, tmp, asm_cp)
        hdet = sha256_file(j2)

        # Negative test: corrupt by removing ClipboardScreen.class
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(jneg, "w") as zout:
            for zi in zin.infolist():
                if zi.filename == "com/simibubi/create/content/equipment/clipboard/ClipboardScreen.class":
                    continue
                if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                    zout.writestr(zi, zin.read(zi.filename), compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(zi, zin.read(zi.filename), compress_type=zipfile.ZIP_STORED)
        rneg, mneg = apply_jar(jneg, tmp, asm_cp)

        verify_zip_integrity(j1)
        bad_jij = _check_jij(j1)
        idem = (r2 == 0 and h1 == h2)
        det = (rdet == 0 and h1 == hdet)
        neg = (rneg == 2)
        print(f"r0=({r0},{m0})")
        print(f"r1=({r1},{m1})")
        print(f"chk=({rc_chk},{m_chk})")
        print(f"r2=({r2},{m2})")
        print(f"det=({rdet},{mdet})")
        print(f"neg=({rneg},{mneg})")
        print(f"IDEM={idem} DET={det} NEG={neg} testzip=None bad_jij={bad_jij} sha={h1}")
        return 0 if (r0 == 1 and r1 == 0 and rc_chk == 0 and idem and det and neg and bad_jij == 0) else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create-Suite Slice 1 Deep Audit OW2 ASM patcher")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    parser.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        return run_self_test(args.jar)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_audit1_") as td:
        tmp = Path(td)
        _compile_patcher(tmp, asm_cp)
        if args.check:
            rc, msg = check_jar(args.jar, tmp, asm_cp)
            print(msg)
            return rc
        rc, msg = apply_jar(args.jar, tmp, asm_cp)
        print(msg)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
