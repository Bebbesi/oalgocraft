#!/usr/bin/env python3
"""
v23 Wave 2 Deep Tech-Mod Audit & Optimization patcher — Create-Suite Slice 2
(Trains, Tracks, Signals & Create Addons) for Create-Suite-26.4.jar (MC 26.4).

Target canonical JAR: C:\\oalgocraft\\_build\\merged-suites-v5\\Create-Suite-26.4.jar
(resolved from client-v4-modlist.txt).

Fixes 38 classes across 5 verified categories:

A. MC 26.4 SDL3 Mouse-Button UI Bugfixes (1=Left, 2=Middle, 3=Right; 13 classes):
   Replaces legacy GLFW 0=Left / 1=Right checks that broke clicks/drags/clears on:
   - BaseShuffleFilterScreen, BlockSlotWidget, WeightEditBox (createshufflefilter)
   - AccessControlScreen, PlayerEditBox (create_access_denied)
   - BogeyMenuScreen, RadialTagCycleMenu (railways)
   - BogieStyleSelectionScreen (create_bb)
   - SalepointConfigScreen (createnumismatics)
   - FunctionIndexScreen, ExpressionPanelScreen, StringPanelScreen, LedPanelScreen (extra_gauges)

B. Memory Leaks (ABI-preserving; 2 classes):
   - ConductorEntity (railways): prunes removed/null players & deduplicates
     RECENTLY_DISMOUNTED_PLAYERS when stopViewing() records a player.
   - NetworkTicker (cna): eliminates wasted ArrayList alloc in addNetwork() and
     removes empty Level entries in removeNetwork() so unloaded Levels can be GC'd.

C. Uncached Reflection Hotspots (2 classes):
   - CopycatsManager.isFeatureEnabled (create_connected): caches FeatureToggle.isEnabled
     Method lookup (removes repeated Class.forName + getMethod + Class[] alloc).
   - RecipeReflection (createfood, 38 callers): caches Class.getMethod lookups via
     ConcurrentHashMap<Class<?>, ConcurrentHashMap<String, Object>> with miss sentinel.

D. Zero-Alloc Hot Tick / Stream / betweenClosedStream / Render Rewrites (6 classes):
   - CrankWheelBlockEntity.addPropagationLocations (create_connected): replaces
     betweenClosedStream(-1..1)^3 + lambda with 12 direct edge-diagonal offsets.
   - ReactorMeltdownExecutor.destroyMultiblockStructure (createnuclear): replaces
     betweenClosedStream(min, max) + lambda with MutableBlockPos x/y/z loop.
   - TradingDepotBehaviour.tick (trading_floor): replaces
     new ArrayList<>(result.stream().filter(...).toList()) with in-place prune.
   - GameEvents.onServerTick (createdieselgenerators): merges containsKey+get into
     single lookup, empty fast-path, and replaces Set.stream().toList().
   - TrackEdgePointHighlighter.clientTick (railways): replaces per-tick
     stream().sorted().filter().limit(1).forEach() with single-pass linear min scan.
   - OmniGearboxRenderer.renderSafe (dndesires): eliminates 2 HashMap allocs,
     12 puts, 12 gets, and Boolean boxing per block per frame via static switch helpers.

E. Hot Tick / Render Direction.values() Clones -> Iterate.directions (15 classes):
   - AlternatorBlockEntity, CreativeEnergyBlockEntity, GeneratorTerminalBlockEntity,
     ModularAccumulatorBlockEntity, AbstractElectricBlockEntity (createaddition)
   - PantographBlockEntity$WireEnergy, CatenaryGeneratorBlockEntity (create_train_parts)
   - RedRouterBlockEntity (cccbridge)
   - ReactorFuelAcceptorBlockEntity, ReactorHeatVentBlockEntity, CoriumBlock,
     SolidCoriumBlock (cna)
   - NutLeavesBlock (garnished)
   - VoidTileRenderer (createutilities)
   - DLModel (mcdragonlib)

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit
F_NEW FrameNodes only (never COMPUTE_FRAMES), verified with CheckClassAdapter +
BasicVerifier before writing. Deterministic ZIP timestamps (1980-01-01 00:00:00),
sorted entries, ZIP_STORED JiJ preserved untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_jars, find_java_tools

TARGET_JAR = "Create-Suite-26.4.jar"
DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCreateSlice2 {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String ITERATE_I = "net/createmod/catnip/api/data/Iterate";
    private static final String DIR_I = "net/minecraft/core/Direction";
    private static final String DIR_ARR_D = "[Lnet/minecraft/core/Direction;";
    private static final String DIR_D = "Lnet/minecraft/core/Direction;";
    private static final String BLOCKPOS_I = "net/minecraft/core/BlockPos";
    private static final String MUT_POS_I = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCKSTATE_I = "net/minecraft/world/level/block/state/BlockState";
    private static final String SERVERLEVEL_I = "net/minecraft/server/level/ServerLevel";
    private static final String BBOX_I = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    private static final String PLAYER_I = "net/minecraft/world/entity/player/Player";
    private static final String ITEMSTACK_I = "net/minecraft/world/item/ItemStack";
    private static final String LEVEL_I = "net/minecraft/world/level/Level";
    private static final String ID_I = "net/minecraft/resources/Identifier";
    private static final String PARTIAL_D = "Ldev/engine_room/flywheel/lib/model/baked/PartialModel;";
    private static final String BOOL_PROP_D = "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;";

    // Category A: SDL3 mouse fixes
    static final String C_SHUFFLE_SCREEN = "com/agent772/createshufflefilter/screen/BaseShuffleFilterScreen.class";
    static final String C_SHUFFLE_SLOT = "com/agent772/createshufflefilter/screen/widget/BlockSlotWidget.class";
    static final String C_SHUFFLE_WEIGHT = "com/agent772/createshufflefilter/screen/widget/WeightEditBox.class";
    static final String C_ACCESS_SCREEN = "net/fw14/createAddons/accessDenied/screen/AccessControlScreen.class";
    static final String C_PLAYER_EDIT = "net/fw14/createAddons/accessDenied/screen/PlayerEditBox.class";
    static final String C_BOGEY_MENU = "com/railwayteam/railways/content/bogey_menu/BogeyMenuScreen.class";
    static final String C_RADIAL_CYCLE = "com/railwayteam/railways/content/cycle_menu/RadialTagCycleMenu.class";
    static final String C_BOGIE_STYLE = "com/weido/create_bb/data/menu/BogieStyleSelectionScreen.class";
    static final String C_SALEPOINT_UI = "dev/ithundxr/createnumismatics/content/salepoint/SalepointConfigScreen.class";
    static final String C_FUNC_INDEX = "net/liukrast/eg/content/logistics/board/FunctionIndexScreen.class";
    static final String C_EXPR_PANEL = "net/liukrast/eg/content/logistics/board/ExpressionPanelScreen.class";
    static final String C_STRING_PANEL = "net/liukrast/eg/content/logistics/board/StringPanelScreen.class";
    static final String C_LED_PANEL = "net/liukrast/eg/content/logistics/board/led/LedPanelScreen.class";

    // Category B: Memory leaks
    static final String C_CONDUCTOR = "com/railwayteam/railways/content/conductor/ConductorEntity.class";
    static final String C_NET_TICKER = "org/antarcticgardens/cna/content/electricity/network/NetworkTicker.class";

    // Category C: Uncached reflection
    static final String C_COPYCATS_MGR = "com/hlysine/create_connected/compat/CopycatsManager.class";
    static final String C_RECIPE_REFL = "dev/averageanime/createfood/lib/recipe/RecipeReflection.class";

    // Category D: Zero-alloc rewrites
    static final String C_CRANK_WHEEL = "com/hlysine/create_connected/content/crankwheel/CrankWheelBlockEntity.class";
    static final String C_MELTDOWN = "net/nuclearteam/createnuclear/content/multiblock/controller/service/ReactorMeltdownExecutor.class";
    static final String C_TRADING_DEPOT = "com/cake/trading_floor/content/trading_depot/behavior/TradingDepotBehaviour.class";
    static final String C_CDG_EVENTS = "com/jesz/createdieselgenerators/events/GameEvents.class";
    static final String C_TRACK_HL = "com/railwayteam/railways/content/qol/TrackEdgePointHighlighter.class";
    static final String C_OMNI_REND = "dev/lopyluna/dndesires/content/blocks/kinetics/omni_gearbox/OmniGearboxRenderer.class";

    // Category E: Direction.values() -> Iterate.directions
    static final Map<String, List<String>> DIR_VAL_TARGETS = new LinkedHashMap<>();
    static {
        DIR_VAL_TARGETS.put("com/mrh0/createaddition/blocks/alternator/AlternatorBlockEntity.class", List.of("tick()V", "updateCache()V"));
        DIR_VAL_TARGETS.put("com/mrh0/createaddition/blocks/creative_energy/CreativeEnergyBlockEntity.class", List.of("tick()V", "updateCache()V"));
        DIR_VAL_TARGETS.put("com/mrh0/createaddition/blocks/generator_terminal/GeneratorTerminalBlockEntity.class", List.of("tick()V", "updateCache()V"));
        DIR_VAL_TARGETS.put("com/mrh0/createaddition/blocks/modular_accumulator/ModularAccumulatorBlockEntity.class", List.of("updateCache()V"));
        DIR_VAL_TARGETS.put("com/mrh0/createaddition/energy/AbstractElectricBlockEntity.class", List.of("outputTick(I)V"));
        DIR_VAL_TARGETS.put("com/tiestoettoet/create_train_parts/content/trains/catenary/PantographBlockEntity$WireEnergy.class", List.of("tick(Z)V"));
        DIR_VAL_TARGETS.put("com/tiestoettoet/create_train_parts/content/trains/catenary/CatenaryGeneratorBlockEntity.class", List.of("pushEnergy()V"));
        DIR_VAL_TARGETS.put("dev/kleinbox/cccbridge/common/minecraft/blockEntity/RedRouterBlockEntity.class", List.of("tick("));
        DIR_VAL_TARGETS.put("org/antarcticgardens/cna/content/nuclear/reactor/fuelacceptor/ReactorFuelAcceptorBlockEntity.class", List.of("tick("));
        DIR_VAL_TARGETS.put("org/antarcticgardens/cna/content/nuclear/reactor/vent/ReactorHeatVentBlockEntity.class", List.of("tick("));
        DIR_VAL_TARGETS.put("org/antarcticgardens/cna/content/nuclear/CoriumBlock.class", List.of("randomTick("));
        DIR_VAL_TARGETS.put("org/antarcticgardens/cna/content/nuclear/SolidCoriumBlock.class", List.of("randomTick("));
        DIR_VAL_TARGETS.put("net/dakotapride/garnished/block/nut/NutLeavesBlock.class", List.of("updateDistance("));
        DIR_VAL_TARGETS.put("me/duquee/createutilities/blocks/voidtypes/VoidTileRenderer.class", List.of("renderPortal("));
        DIR_VAL_TARGETS.put("de/mrjulsen/mcdragonlib/client/model/mesh/DLModel.class", List.of("render("));
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static MethodNode findMethodPrefix(ClassNode cn, String prefix) {
        for (MethodNode mn : cn.methods) {
            if ((mn.name + mn.desc).startsWith(prefix)) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static void verifyAndWrite(ClassNode cn, Map<String, byte[]> outMap, String entry) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // CheckClassAdapter + BasicVerifier
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, false), 0);
        for (MethodNode mn : check.methods) {
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier FAILED on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        // Extra CheckClassAdapter pass
        ClassReader cr2 = new ClassReader(bytes);
        CheckClassAdapter.verify(cr2, false, pw);
        String err = sw.toString();
        if (!err.isEmpty()) {
            // Filter out ClassNotFound lines from missing MC cp classes during CheckClassAdapter.verify
            StringBuilder real = new StringBuilder();
            for (String line : err.split("\n")) {
                if (!line.contains("TypeNotPresentException") && !line.trim().isEmpty()) {
                    real.append(line).append('\n');
                }
            }
            if (err.contains("AnalyzerException") && !err.contains("ClassNotFoundException") && !err.contains("NoClassDefFoundError")) {
                throw new RuntimeException("CheckClassAdapter FAILED on " + check.name + ":\n" + err);
            }
        }
        outMap.put(entry, bytes);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isIload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == var;
    }

    private static boolean isBtnCall(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && "net/minecraft/client/input/MouseButtonEvent".equals(mi.owner)
            && "button".equals(mi.name) && "()I".equals(mi.desc);
    }

    // Helper: replace single-pass mouse button checks in a MethodNode
    private static int patchMouseBtnChecks(MethodNode mn, int varIdx, boolean useBtnCall, boolean fix0to1, boolean fix1to3, boolean fixEq0toEq1, boolean fixTernary0to1) {
        int changed = 0;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            AbstractInsnNode cur = arr[i];
            boolean matchSrc = useBtnCall ? isBtnCall(cur) : isIload(cur, varIdx);
            if (!matchSrc) continue;
            AbstractInsnNode n1 = nextReal(cur);
            if (n1 == null) continue;
            if (fix0to1 && n1.getOpcode() == Opcodes.IFNE) {
                JumpInsnNode ji = (JumpInsnNode) n1;
                mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                ji.setOpcode(Opcodes.IF_ICMPNE);
                changed++;
            } else if (fixEq0toEq1 && n1.getOpcode() == Opcodes.IFEQ) {
                JumpInsnNode ji = (JumpInsnNode) n1;
                mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                ji.setOpcode(Opcodes.IF_ICMPEQ);
                changed++;
            } else if (fix1to3 && n1.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode n2 = nextReal(n1);
                if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                    mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                    changed++;
                }
            }
        }
        return changed;
    }

    private static boolean hasMousePatched(MethodNode mn, int varIdx, boolean useBtnCall, boolean need1, boolean need3, boolean needEq1) {
        boolean found1 = false, found3 = false, foundEq1 = false;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            AbstractInsnNode cur = arr[i];
            boolean matchSrc = useBtnCall ? isBtnCall(cur) : isIload(cur, varIdx);
            if (!matchSrc) continue;
            AbstractInsnNode n1 = nextReal(cur);
            if (n1 == null) continue;
            if (n1.getOpcode() == Opcodes.IFNE || n1.getOpcode() == Opcodes.IFEQ) return false;
            if (n1.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode n2 = nextReal(n1);
                if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) found1 = true;
                if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPEQ) foundEq1 = true;
            }
            if (n1.getOpcode() == Opcodes.ICONST_3) {
                AbstractInsnNode n2 = nextReal(n1);
                if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) found3 = true;
            }
        }
        return (!need1 || found1) && (!need3 || found3) && (!needEq1 || foundEq1);
    }

    // ---- Patch individual classes ----
    private static String processClass(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        // E: Direction.values()
        if (DIR_VAL_TARGETS.containsKey(entry)) {
            ClassNode cn = readClass(bytes);
            List<String> targets = DIR_VAL_TARGETS.get(entry);
            int remaining = 0;
            for (MethodNode mn : cn.methods) {
                String sig = mn.name + mn.desc;
                boolean match = false;
                for (String t : targets) if (sig.startsWith(t)) { match = true; break; }
                if (!match) continue;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && DIR_I.equals(mi.owner) && "values".equals(mi.name) && ("()" + DIR_ARR_D).equals(mi.desc)) {
                        remaining++;
                    }
                }
            }
            if (remaining == 0) return "PATCHED";
            if (!apply) return "UNPATCHED";
            int fixed = 0;
            for (MethodNode mn : cn.methods) {
                String sig = mn.name + mn.desc;
                boolean match = false;
                for (String t : targets) if (sig.startsWith(t)) { match = true; break; }
                if (!match) continue;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && DIR_I.equals(mi.owner) && "values".equals(mi.name) && ("()" + DIR_ARR_D).equals(mi.desc)) {
                        mn.instructions.set(insn, new FieldInsnNode(Opcodes.GETSTATIC, ITERATE_I, "directions", DIR_ARR_D));
                        fixed++;
                    }
                    insn = next;
                }
            }
            if (fixed != remaining) throw new RuntimeException("Direction.values mismatch on " + entry);
            verifyAndWrite(cn, outMap, entry);
            return "FIXED(" + fixed + ")";
        }

        // A: SDL3 mouse fixes
        if (entry.equals(C_SHUFFLE_SCREEN)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", -1, true, true, false, false, 1);
        }
        if (entry.equals(C_SHUFFLE_SLOT)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 3, false, true, true, false, 2);
        }
        if (entry.equals(C_SHUFFLE_WEIGHT)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", -1, true, true, false, false, 1);
        }
        if (entry.equals(C_ACCESS_SCREEN)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, false, true, false, false, 2);
        }
        if (entry.equals(C_PLAYER_EDIT)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, false, false, true, false, 1);
        }
        if (entry.equals(C_RADIAL_CYCLE)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(DDI)Z", 5, false, true, false, false, 1);
        }
        if (entry.equals(C_BOGIE_STYLE)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(DDI)Z", 5, false, true, true, false, 2);
        }
        if (entry.equals(C_FUNC_INDEX)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, false, false, false, true, 1);
        }
        if (entry.equals(C_EXPR_PANEL)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(DDI)Z", 5, false, true, false, false, 1);
        }
        if (entry.equals(C_STRING_PANEL)) {
            return handleMouseSingle(entry, bytes, apply, outMap, "mouseClicked", "(DDI)Z", 5, false, true, false, false, 1);
        }
        if (entry.equals(C_LED_PANEL)) {
            ClassNode cn = readClass(bytes);
            MethodNode mn = findMethod(cn, "mouseClicked", "(DDI)Z");
            if (mn == null) throw new RuntimeException("Missing method in " + entry);
            if (hasMousePatched(mn, 5, false, true, true, true)) return "PATCHED";
            if (!apply) return "UNPATCHED";
            int c = patchMouseBtnChecks(mn, 5, false, true, true, true, false);
            if (c != 3) throw new RuntimeException("Expected 3 mouse fixes in LedPanelScreen, got " + c);
            verifyAndWrite(cn, outMap, entry);
            return "FIXED(" + c + ")";
        }
        if (entry.equals(C_BOGEY_MENU) || entry.equals(C_SALEPOINT_UI)) {
            ClassNode cn = readClass(bytes);
            MethodNode m1 = findMethod(cn, "mouseClicked", "(DDI)Z");
            MethodNode m2 = findMethod(cn, "mouseReleased", "(DDI)Z");
            if (m1 == null || m2 == null) throw new RuntimeException("Missing methods in " + entry);
            if (hasMousePatched(m1, 5, false, true, false, false) && hasMousePatched(m2, 5, false, true, false, false)) return "PATCHED";
            if (!apply) return "UNPATCHED";
            int c = patchMouseBtnChecks(m1, 5, false, true, false, false, false)
                  + patchMouseBtnChecks(m2, 5, false, true, false, false, false);
            if (c != 2) throw new RuntimeException("Expected 2 mouse fixes in " + entry + ", got " + c);
            verifyAndWrite(cn, outMap, entry);
            return "FIXED(" + c + ")";
        }

        // B: Memory leaks
        if (entry.equals(C_CONDUCTOR)) return patchConductor(entry, bytes, apply, outMap);
        if (entry.equals(C_NET_TICKER)) return patchNetworkTicker(entry, bytes, apply, outMap);

        // C: Uncached reflection
        if (entry.equals(C_COPYCATS_MGR)) return patchCopycatsManager(entry, bytes, apply, outMap);
        if (entry.equals(C_RECIPE_REFL)) return patchRecipeReflection(entry, bytes, apply, outMap);

        // D: Zero-alloc rewrites
        if (entry.equals(C_CRANK_WHEEL)) return patchCrankWheel(entry, bytes, apply, outMap);
        if (entry.equals(C_MELTDOWN)) return patchMeltdown(entry, bytes, apply, outMap);
        if (entry.equals(C_TRADING_DEPOT)) return patchTradingDepot(entry, bytes, apply, outMap);
        if (entry.equals(C_CDG_EVENTS)) return patchCdgGameEvents(entry, bytes, apply, outMap);
        if (entry.equals(C_TRACK_HL)) return patchTrackHighlighter(entry, bytes, apply, outMap);
        if (entry.equals(C_OMNI_REND)) return patchOmniGearboxRenderer(entry, bytes, apply, outMap);

        throw new RuntimeException("Unhandled entry: " + entry);
    }

    private static String handleMouseSingle(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap,
                                            String name, String desc, int varIdx, boolean useBtnCall,
                                            boolean f01, boolean f13, boolean fEq01, int expected) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new RuntimeException("Missing " + name + desc + " in " + entry);
        if (hasMousePatched(mn, varIdx, useBtnCall, f01, f13, fEq01)) return "PATCHED";
        if (!apply) return "UNPATCHED";
        int c = patchMouseBtnChecks(mn, varIdx, useBtnCall, f01, f13, fEq01, false);
        if (c != expected) throw new RuntimeException("Expected " + expected + " mouse fixes in " + entry + ", got " + c);
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(" + c + ")";
    }

    // B1: ConductorEntity — prune removed players & dedup in startViewing
    private static String patchConductor(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$addDismounted", "(Ljava/util/List;Ljava/lang/Object;)Z")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        // Add helper method: oalgo$addDismounted(List list, Object playerObj) -> boolean
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addDismounted", "(Ljava/util/List;Ljava/lang/Object;)Z", null, null);
        InsnList il = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lRemove = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        // int i = list.size() - 1;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // boolean exists = false;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // while (i >= 0)
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLT, lAfterLoop));
        // Object e = list.get(i);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (e == null || ((Player)e).isRemoved()) remove
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRemove));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER_I));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER_I, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(lRemove);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Object"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        LabelNode lDec = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.GOTO, lDec));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Object"}, 0, new Object[0]));
        // if (e == playerObj) exists = true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDec));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lDec);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(2, -1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lAfterLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lRetFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Object", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Redirect List.add(Object)Z in stopViewing after GETSTATIC RECENTLY_DISMOUNTED_PLAYERS
        MethodNode sv = findMethod(cn, "stopViewing", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        if (sv == null) throw new RuntimeException("Missing stopViewing");
        int patched = 0;
        for (AbstractInsnNode n = sv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "RECENTLY_DISMOUNTED_PLAYERS".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n2 instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner)
                    && "add".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                    sv.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$addDismounted", "(Ljava/util/List;Ljava/lang/Object;)Z", false));
                    patched++;
                }
            }
        }
        if (patched != 1) throw new RuntimeException("Expected 1 RECENTLY_DISMOUNTED_PLAYERS.add, got " + patched);
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // B2: NetworkTicker (Create: New Age) — stop wasting ArrayList in addNetwork & evict empty Level key in removeNetwork
    private static String patchNetworkTicker(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$getOrCreate", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        // oalgo$getOrCreate(Map, Object) -> List
        MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getOrCreate", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;", null, null);
        InsnList il = h1.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "java/lang/Object", "java/util/List"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h1);

        // oalgo$removeAndPrune(Map, Object, Object) -> void
        MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$removeAndPrune", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V", null, null);
        InsnList il2 = h2.instructions;
        LabelNode lEnd = new LabelNode();
        il2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il2.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il2.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il2.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
        il2.add(new InsnNode(Opcodes.POP));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il2.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il2.add(new InsnNode(Opcodes.POP));
        il2.add(lEnd);
        il2.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object", "java/util/List"}, 0, new Object[0]));
        il2.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h2);

        // Rewrite addNetwork cleanly
        MethodNode addM = findMethod(cn, "addNetwork", "(Lorg/antarcticgardens/cna/content/electricity/network/ElectricalNetwork;)V");
        MethodNode remM = findMethod(cn, "removeNetwork", "(Lorg/antarcticgardens/cna/content/electricity/network/ElectricalNetwork;)V");
        if (addM == null || remM == null) throw new RuntimeException("Missing addNetwork/removeNetwork");
        String EN = "org/antarcticgardens/cna/content/electricity/network/ElectricalNetwork";
        addM.instructions.clear();
        addM.tryCatchBlocks.clear();
        addM.localVariables = null;
        InsnList a = addM.instructions;
        LabelNode aOk = new LabelNode();
        LabelNode aDone = new LabelNode();
        a.add(new VarInsnNode(Opcodes.ALOAD, 0));
        a.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EN, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
        a.add(new VarInsnNode(Opcodes.ASTORE, 1));
        a.add(new VarInsnNode(Opcodes.ALOAD, 1));
        a.add(new JumpInsnNode(Opcodes.IFNONNULL, aOk));
        a.add(new InsnNode(Opcodes.RETURN));
        a.add(aOk);
        a.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{EN, LEVEL_I}, 0, new Object[0]));
        a.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "networks", "Ljava/util/Map;"));
        a.add(new VarInsnNode(Opcodes.ALOAD, 1));
        a.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getOrCreate", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;", false));
        a.add(new VarInsnNode(Opcodes.ASTORE, 2));
        a.add(new VarInsnNode(Opcodes.ALOAD, 2));
        a.add(new VarInsnNode(Opcodes.ALOAD, 0));
        a.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        a.add(new JumpInsnNode(Opcodes.IFNE, aDone));
        a.add(new VarInsnNode(Opcodes.ALOAD, 2));
        a.add(new VarInsnNode(Opcodes.ALOAD, 0));
        a.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        a.add(new InsnNode(Opcodes.POP));
        a.add(aDone);
        a.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{EN, LEVEL_I, "java/util/List"}, 0, new Object[0]));
        a.add(new InsnNode(Opcodes.RETURN));

        remM.instructions.clear();
        remM.tryCatchBlocks.clear();
        remM.localVariables = null;
        InsnList r = remM.instructions;
        r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "networks", "Ljava/util/Map;"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EN, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeAndPrune", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V", false));
        r.add(new InsnNode(Opcodes.RETURN));

        verifyAndWrite(cn, outMap, entry);
        return "FIXED(2)";
    }

    // C1: CopycatsManager.isFeatureEnabled — cache FeatureToggle.isEnabled Method
    private static String patchCopycatsManager(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasField(cn, "OALGO_FT_INIT")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "OALGO_FT_INIT", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "OALGO_FT_METHOD", "Ljava/lang/reflect/Method;", null, null));

        // Helper: oalgo$getFtMethod() -> Method (or null if unavailable)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getFtMethod", "()Ljava/lang/reflect/Method;", null, null);
        LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
        LabelNode lInit = new LabelNode(), lAfterInit = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ReflectiveOperationException"));
        InsnList il = h.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_FT_INIT", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInit));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_FT_METHOD", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lInit);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(lTryStart);
        il.add(new LdcInsnNode("com.copycatsplus.copycats.config.FeatureToggle"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("isEnabled"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(ID_I)));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterInit));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/reflect/Method"}, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterInit);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/reflect/Method"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_FT_METHOD", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_FT_INIT", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        // Rewrite isFeatureEnabled(Identifier)Z cleanly
        MethodNode mn = findMethod(cn, "isFeatureEnabled", "(L" + ID_I + ";)Z");
        if (mn == null) throw new RuntimeException("Missing isFeatureEnabled");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lRetFalse = new LabelNode(), lInvoke = new LabelNode(), lTS = new LabelNode(), lTE = new LabelNode(), lC = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTS, lTE, lC, "java/lang/ReflectiveOperationException"));
        InsnList m = mn.instructions;
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "existsInCopycats", "(L" + ID_I + ";)Z", false));
        m.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        m.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/hlysine/create_connected/compat/Mods", "COPYCATS", "Lcom/hlysine/create_connected/compat/Mods;"));
        m.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hlysine/create_connected/compat/Mods", "isLoaded", "()Z", false));
        m.add(new JumpInsnNode(Opcodes.IFNE, lInvoke));
        m.add(lRetFalse);
        m.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ID_I}, 0, new Object[0]));
        m.add(new InsnNode(Opcodes.ICONST_0));
        m.add(new InsnNode(Opcodes.IRETURN));
        m.add(lInvoke);
        m.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ID_I}, 0, new Object[0]));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getFtMethod", "()Ljava/lang/reflect/Method;", false));
        m.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lHaveMethod = new LabelNode();
        m.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMethod));
        m.add(new InsnNode(Opcodes.ICONST_1));
        m.add(new InsnNode(Opcodes.IRETURN));
        m.add(lHaveMethod);
        m.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ID_I, "java/lang/reflect/Method"}, 0, new Object[0]));
        m.add(lTS);
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new InsnNode(Opcodes.ACONST_NULL));
        m.add(new InsnNode(Opcodes.ICONST_1));
        m.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        m.add(new InsnNode(Opcodes.DUP));
        m.add(new InsnNode(Opcodes.ICONST_0));
        m.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/hlysine/create_connected/compat/Mods", "COPYCATS", "Lcom/hlysine/create_connected/compat/Mods;"));
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_I, "getPath", "()Ljava/lang/String;", false));
        m.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hlysine/create_connected/compat/Mods", "rl", "(Ljava/lang/String;)L" + ID_I + ";", false));
        m.add(new InsnNode(Opcodes.AASTORE));
        m.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        m.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        m.add(lTE);
        m.add(new InsnNode(Opcodes.IRETURN));
        m.add(lC);
        m.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ID_I, "java/lang/reflect/Method"}, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        m.add(new InsnNode(Opcodes.POP));
        m.add(new InsnNode(Opcodes.ICONST_1));
        m.add(new InsnNode(Opcodes.IRETURN));

        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // C2: RecipeReflection — cache Class.getMethod calls across all 8 methods
    private static String patchRecipeReflection(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasField(cn, "OALGO_NOARG_CACHE")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "OALGO_NOARG_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "OALGO_STACK_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_NOARG_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_STACK_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clinit.instructions.insert(ci);

        // Helper: oalgo$getMethod(Class cls, String name, Class[] params) -> Method throws NoSuchMethodException
        MethodNode gm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getMethod", "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;",
            null, new String[]{"java/lang/NoSuchMethodException"});
        InsnList il = gm.instructions;
        LabelNode lCheckStack = new LabelNode(), lFallback = new LabelNode(), lHaveMap = new LabelNode();
        LabelNode lLookup = new LabelNode(), lTS = new LabelNode(), lTE = new LabelNode(), lCatch = new LabelNode();
        LabelNode lCheckHit = new LabelNode(), lMiss = new LabelNode();
        gm.tryCatchBlocks.add(new TryCatchBlockNode(lTS, lTE, lCatch, "java/lang/NoSuchMethodException"));
        // ConcurrentHashMap root;
        // if (params == null || params.length == 0) root = OALGO_NOARG_CACHE;
        // else if (params.length == 1 && params[0] == ItemStack.class) root = OALGO_STACK_CACHE;
        // else return cls.getMethod(name, params);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        LabelNode lUseNoArg = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUseNoArg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckStack));
        il.add(lUseNoArg);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;"}, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_NOARG_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveMap));

        il.add(lCheckStack);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new LdcInsnNode(Type.getObjectType(ITEMSTACK_I)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_STACK_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveMap));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lHaveMap);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        // ConcurrentHashMap perClass = (ConcurrentHashMap) root.get(cls);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLookup));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLookup));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lLookup);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;", "java/util/concurrent/ConcurrentHashMap", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckHit));
        il.add(lTS);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lTE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Method"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;", "java/util/concurrent/ConcurrentHashMap", "java/util/concurrent/ConcurrentHashMap", "java/lang/Object"}, 1, new Object[]{"java/lang/NoSuchMethodException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(lCheckHit);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;", "java/util/concurrent/ConcurrentHashMap", "java/util/concurrent/ConcurrentHashMap", "java/lang/Object"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Method"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/lang/Class", "java/lang/String", "[Ljava/lang/Class;", "java/util/concurrent/ConcurrentHashMap", "java/util/concurrent/ConcurrentHashMap", "java/lang/Object"}, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/NoSuchMethodException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/NoSuchMethodException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(gm);

        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if ("oalgo$getMethod".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/Class".equals(mi.owner) && "getMethod".equals(mi.name)
                    && "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;".equals(mi.desc)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$getMethod", "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
                    replaced++;
                }
            }
        }
        if (replaced != 8) throw new RuntimeException("Expected 8 getMethod replacements in RecipeReflection, got " + replaced);
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(" + replaced + ")";
    }

    // D1: CrankWheelBlockEntity.addPropagationLocations — 12 direct edge-diagonals instead of betweenClosedStream
    private static String patchCrankWheel(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$addEdgeDiagonals", "(L" + BLOCKPOS_I + ";Ljava/util/List;)V")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addEdgeDiagonals", "(L" + BLOCKPOS_I + ";Ljava/util/List;)V", null, null);
        InsnList il = h.instructions;
        int[][] offs = {
            {-1,-1,0}, {-1,0,-1}, {-1,0,1}, {-1,1,0},
            {0,-1,-1}, {0,-1,1},  {0,1,-1}, {0,1,1},
            {1,-1,0},  {1,0,-1},  {1,0,1},  {1,1,0}
        };
        for (int[] o : offs) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(o[0] == -1 ? Opcodes.ICONST_M1 : (o[0] == 0 ? Opcodes.ICONST_0 : Opcodes.ICONST_1)));
            il.add(new InsnNode(o[1] == -1 ? Opcodes.ICONST_M1 : (o[1] == 0 ? Opcodes.ICONST_0 : Opcodes.ICONST_1)));
            il.add(new InsnNode(o[2] == -1 ? Opcodes.ICONST_M1 : (o[2] == 0 ? Opcodes.ICONST_0 : Opcodes.ICONST_1)));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS_I, "offset", "(III)L" + BLOCKPOS_I + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
        }
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCKSTATE_I + ";Ljava/util/List;)Ljava/util/List;");
        if (mn == null) throw new RuntimeException("Missing addPropagationLocations");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList m = mn.instructions;
        LabelNode lLarge = new LabelNode();
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/simibubi/create/content/kinetics/simpleRelays/ICogWheel", "isLargeCog", "(L" + BLOCKSTATE_I + ";)Z", true));
        m.add(new JumpInsnNode(Opcodes.IFNE, lLarge));
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/simibubi/create/content/kinetics/crank/HandCrankBlockEntity",
            "addPropagationLocations", "(Lcom/simibubi/create/content/kinetics/base/IRotate;L" + BLOCKSTATE_I + ";Ljava/util/List;)Ljava/util/List;", false));
        m.add(new InsnNode(Opcodes.ARETURN));
        m.add(lLarge);
        m.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "com/simibubi/create/content/kinetics/base/IRotate", BLOCKSTATE_I, "java/util/List"}, 0, new Object[0]));
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "L" + BLOCKPOS_I + ";"));
        m.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addEdgeDiagonals", "(L" + BLOCKPOS_I + ";Ljava/util/List;)V", false));
        m.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.add(new InsnNode(Opcodes.ARETURN));

        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // D2: ReactorMeltdownExecutor.destroyMultiblockStructure — MutableBlockPos loop instead of betweenClosedStream
    private static String patchMeltdown(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$destroyBox", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";)V")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$destroyBox", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";)V", null, null);
        InsnList il = h.instructions;
        LabelNode lX = new LabelNode(), lEndX = new LabelNode(), lY = new LabelNode(), lEndY = new LabelNode(), lZ = new LabelNode(), lEndZ = new LabelNode();
        LabelNode lTS = new LabelNode(), lTE = new LabelNode(), lCatch = new LabelNode(), lNextZ = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTS, lTE, lCatch, "java/lang/Exception"));
        il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS_I));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS_I, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "minX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "maxX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "minY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "maxY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "minZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX_I, "maxZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(lX);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndX));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lY);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndY));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(lZ);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS_I, "set", "(III)L" + MUT_POS_I + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS_I, "immutable", "()L" + BLOCKPOS_I + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(lTS);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVERLEVEL_I, "destroyBlock", "(L" + BLOCKPOS_I + ";Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTE);
        il.add(new JumpInsnNode(Opcodes.GOTO, lNextZ));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCKPOS_I}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/nuclearteam/createnuclear/CreateNuclear", "LOGGER", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("[MeltdownDebug] failed to destroy {} while clearing reactor structure: {}"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
        il.add(lNextZ);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        il.add(lEndZ);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));
        il.add(lEndY);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));
        il.add(lEndX);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{SERVERLEVEL_I, BBOX_I, MUT_POS_I, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "destroyMultiblockStructure", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";)V");
        if (mn == null) throw new RuntimeException("Missing destroyMultiblockStructure");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lGo = new LabelNode(), lTS2 = new LabelNode(), lTE2 = new LabelNode(), lFin = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTS2, lTE2, lFin, null));
        InsnList m = mn.instructions;
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new JumpInsnNode(Opcodes.IFNONNULL, lGo));
        m.add(new InsnNode(Opcodes.RETURN));
        m.add(lGo);
        m.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVERLEVEL_I, BBOX_I}, 0, new Object[0]));
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new InsnNode(Opcodes.ICONST_1));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "forceLoadChunks", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";Z)V", false));
        m.add(lTS2);
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$destroyBox", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";)V", false));
        m.add(lTE2);
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new InsnNode(Opcodes.ICONST_0));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "forceLoadChunks", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";Z)V", false));
        m.add(new InsnNode(Opcodes.RETURN));
        m.add(lFin);
        m.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVERLEVEL_I, BBOX_I}, 1, new Object[]{"java/lang/Throwable"}));
        m.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.add(new InsnNode(Opcodes.ICONST_0));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "forceLoadChunks", "(L" + SERVERLEVEL_I + ";L" + BBOX_I + ";Z)V", false));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new InsnNode(Opcodes.ATHROW));

        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // D3: TradingDepotBehaviour.tick — replace new ArrayList<>(result.stream().filter(...).toList()) with in-place prune
    private static String patchTradingDepot(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$pruneEmpty", "(Ljava/util/List;)Ljava/util/List;")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$pruneEmpty", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lDec = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMSTACK_I));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK_I, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDec));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lDec);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(1, -1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new RuntimeException("Missing tick()V");
        // Replace sequence: NEW ArrayList, DUP, ALOAD 0, GETFIELD result, stream, indy, filter, toList, INVOKESPECIAL ArrayList.<init>(Collection)
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)) {
                AbstractInsnNode cur = n;
                boolean ok = false;
                for (int k = 0; k < 30 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name)
                        && "(Ljava/util/Collection;)V".equals(mi.desc)) {
                        start = n;
                        end = cur;
                        ok = true;
                        break;
                    }
                }
                if (ok) break;
            }
        }
        if (start == null || end == null) throw new RuntimeException("Could not find stream prune sequence in TradingDepotBehaviour.tick");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "result", "Ljava/util/List;"));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pruneEmpty", "(Ljava/util/List;)Ljava/util/List;", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // D4: createdieselgenerators GameEvents.onServerTick — single lookup + empty fast-path + no Stream
    private static String patchCdgGameEvents(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$snapshotToExplode", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;")) return "PATCHED";
        if (!apply) return "UNPATCHED";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$snapshotToExplode", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "java/lang/Object", "java/util/Set"}, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (mn == null) throw new RuntimeException("Missing onServerTick");
        // Replace: GETSTATIC toExplode, ALOAD 1, INVOKEINTERFACE Map.get, CHECKCAST Set, stream, toList
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "toExplode".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n2 instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "get".equals(mi.name)) {
                    AbstractInsnNode cur = n2;
                    for (int k = 0; k < 5 && cur != null; k++, cur = nextReal(cur)) {
                        if (cur instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "toList".equals(m2.name)) {
                            start = fi;
                            end = cur;
                            break;
                        }
                    }
                }
            }
            if (start != null) break;
        }
        if (start == null || end == null) throw new RuntimeException("Could not locate toExplode.stream().toList()");
        InsnList rep = new InsnList();
        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "toExplode", "Ljava/util/Map;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$snapshotToExplode", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // D5: TrackEdgePointHighlighter.clientTick — replace stream().sorted().filter().limit(1).forEach() with linear min scan
    private static String patchTrackHighlighter(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        String EDGE_I = "com/simibubi/create/content/trains/graph/TrackEdge";
        String LOC_I = "com/simibubi/create/content/trains/graph/TrackGraphLocation";
        String TEP_I = "com/simibubi/create/content/trains/signal/TrackEdgePoint";
        String MC_I = "net/minecraft/client/Minecraft";
        String hDesc = "(Ljava/util/List;L" + EDGE_I + ";L" + LOC_I + ";L" + MC_I + ";)V";
        if (hasMethod(cn, "oalgo$highlightClosest", hDesc)) return "PATCHED";
        if (!apply) return "UNPATCHED";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$highlightClosest", hDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lAfter = new LabelNode(), lEnd = new LabelNode();
        // TrackEdgePoint best = null; double bestDist = 0.5;
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new LdcInsnNode(0.5d));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", EDGE_I, LOC_I, MC_I, TEP_I, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TEP_I));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // double d = Math.abs(tep.getLocationOn(edge) - loc.position);
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEP_I, "getLocationOn", "(L" + EDGE_I + ";)D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LOC_I, "position", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 10));
        // if (d < bestDist) { bestDist = d; best = tep; }
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", EDGE_I, LOC_I, MC_I, TEP_I, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lAfter);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", EDGE_I, LOC_I, MC_I, TEP_I, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$clientTick$3", "(L" + MC_I + ";L" + TEP_I + ";)V", false));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", EDGE_I, LOC_I, MC_I, TEP_I, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "clientTick", "(L" + MC_I + ";)V");
        if (mn == null) throw new RuntimeException("Missing clientTick");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode cur = mi;
                for (int k = 0; k < 20 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "forEach".equals(m2.name)) {
                        start = mi;
                        end = cur;
                        break;
                    }
                }
            }
            if (start != null) break;
        }
        if (start == null || end == null) throw new RuntimeException("Could not find stream pipeline in TrackEdgePointHighlighter.clientTick");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 12));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 13));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$highlightClosest", hDesc, false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(1)";
    }

    // D6: OmniGearboxRenderer.renderSafe — remove 2 HashMap allocs/frame via static switch helpers
    private static String patchOmniGearboxRenderer(String entry, byte[] bytes, boolean apply, Map<String, byte[]> outMap) {
        ClassNode cn = readClass(bytes);
        if (hasMethod(cn, "oalgo$panelFor", "(" + DIR_D + ")" + PARTIAL_D)) return "PATCHED";
        if (!apply) return "UNPATCHED";

        String PM = "dev/lopyluna/dndesires/register/client/DesiresPartialModels";
        String OB = "dev/lopyluna/dndesires/content/blocks/kinetics/omni_gearbox/OmniGearboxBlock";

        // oalgo$panelFor(Direction) -> PartialModel
        MethodNode hp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$panelFor", "(" + DIR_D + ")" + PARTIAL_D, null, null);
        InsnList ip = hp.instructions;
        LabelNode[] pLabels = new LabelNode[6];
        for (int i = 0; i < 6; i++) pLabels[i] = new LabelNode();
        LabelNode pDef = new LabelNode();
        ip.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR_I, "ordinal", "()I", false));
        // Direction ordinals: DOWN=0, UP=1, NORTH=2, SOUTH=3, WEST=4, EAST=5
        ip.add(new TableSwitchInsnNode(0, 5, pDef, pLabels));
        String[] pFields = {"BOTTOM_PANEL", "TOP_PANEL", "NORTH_PANEL", "SOUTH_PANEL", "WEST_PANEL", "EAST_PANEL"};
        for (int i = 0; i < 6; i++) {
            ip.add(pLabels[i]);
            ip.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{DIR_I}, 0, new Object[0]));
            ip.add(new FieldInsnNode(Opcodes.GETSTATIC, PM, pFields[i], PARTIAL_D));
            ip.add(new InsnNode(Opcodes.ARETURN));
        }
        ip.add(pDef);
        ip.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{DIR_I}, 0, new Object[0]));
        ip.add(new InsnNode(Opcodes.ACONST_NULL));
        ip.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hp);

        // oalgo$hasShaft(BlockState, Direction) -> boolean
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$hasShaft", "(L" + BLOCKSTATE_I + ";" + DIR_D + ")Z", null, null);
        InsnList is = hs.instructions;
        LabelNode[] sLabels = new LabelNode[6];
        for (int i = 0; i < 6; i++) sLabels[i] = new LabelNode();
        LabelNode sDef = new LabelNode();
        is.add(new VarInsnNode(Opcodes.ALOAD, 1));
        is.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR_I, "ordinal", "()I", false));
        is.add(new TableSwitchInsnNode(0, 5, sDef, sLabels));
        String[] sFields = {"DOWN_SHAFT", "UP_SHAFT", "NORTH_SHAFT", "SOUTH_SHAFT", "WEST_SHAFT", "EAST_SHAFT"};
        for (int i = 0; i < 6; i++) {
            is.add(sLabels[i]);
            is.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{BLOCKSTATE_I, DIR_I}, 0, new Object[0]));
            is.add(new VarInsnNode(Opcodes.ALOAD, 0));
            is.add(new FieldInsnNode(Opcodes.GETSTATIC, OB, sFields[i], BOOL_PROP_D));
            is.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKSTATE_I, "getValue",
                "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
            is.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            is.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            is.add(new InsnNode(Opcodes.IRETURN));
        }
        is.add(sDef);
        is.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{BLOCKSTATE_I, DIR_I}, 0, new Object[0]));
        is.add(new InsnNode(Opcodes.ICONST_0));
        is.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hs);

        MethodNode mn = findMethodPrefix(cn, "renderSafe(Ldev/lopyluna/dndesires/content/blocks/kinetics/omni_gearbox/OmniGearboxBE;");
        if (mn == null) throw new RuntimeException("Missing renderSafe");
        // Replace both HashMap setups with ACONST_NULL ASTORE 11 / 12 (never read again after replacing .get!)
        AbstractInsnNode firstNew = null, loopStart = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (firstNew == null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                firstNew = n;
            }
            if (firstNew != null && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && ITERATE_I.equals(fi.owner) && "directions".equals(fi.name)) {
                loopStart = n;
                break;
            }
        }
        if (firstNew == null || loopStart == null) throw new RuntimeException("Missing HashMap setup block in OmniGearboxRenderer");
        InsnList nulls = new InsnList();
        nulls.add(new InsnNode(Opcodes.ACONST_NULL));
        nulls.add(new VarInsnNode(Opcodes.ASTORE, 11));
        nulls.add(new InsnNode(Opcodes.ACONST_NULL));
        nulls.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.insertBefore(firstNew, nulls);
        for (AbstractInsnNode cur = firstNew; cur != loopStart; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        // Update frames referencing HashMap/Map in slots 11/12 to Object/Null
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null) {
                for (int i = 0; i < fn.local.size(); i++) {
                    Object o = fn.local.get(i);
                    if ("java/util/HashMap".equals(o) || "java/util/Map".equals(o)) {
                        fn.local.set(i, Opcodes.NULL);
                    }
                }
            }
        }
        // Replace: ALOAD 12, ALOAD 16, Map.get, CHECKCAST Boolean, booleanValue -> ALOAD 9, ALOAD 16, oalgo$hasShaft
        // Replace: ALOAD 11, ALOAD 16, Map.get, CHECKCAST PartialModel -> ALOAD 16, oalgo$panelFor
        int g1 = 0, g2 = 0;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && (v.var == 11 || v.var == 12)) {
                AbstractInsnNode n1 = nextReal(v);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2);
                if (n2 instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "get".equals(mi.name)) {
                    if (v.var == 12) {
                        AbstractInsnNode n4 = nextReal(n3);
                        InsnList r = new InsnList();
                        r.add(new VarInsnNode(Opcodes.ALOAD, 9));
                        r.add(new VarInsnNode(Opcodes.ALOAD, 16));
                        r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasShaft", "(L" + BLOCKSTATE_I + ";" + DIR_D + ")Z", false));
                        mn.instructions.insertBefore(v, r);
                        mn.instructions.remove(v);
                        mn.instructions.remove(n1);
                        mn.instructions.remove(n2);
                        mn.instructions.remove(n3);
                        mn.instructions.remove(n4);
                        g1++;
                    } else {
                        InsnList r = new InsnList();
                        r.add(new VarInsnNode(Opcodes.ALOAD, 16));
                        r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$panelFor", "(" + DIR_D + ")" + PARTIAL_D, false));
                        mn.instructions.insertBefore(v, r);
                        mn.instructions.remove(v);
                        mn.instructions.remove(n1);
                        mn.instructions.remove(n2);
                        mn.instructions.remove(n3);
                        g2++;
                    }
                }
            }
        }
        if (g1 != 1 || g2 != 1) throw new RuntimeException("OmniGearboxRenderer replacements g1=" + g1 + " g2=" + g2);
        verifyAndWrite(cn, outMap, entry);
        return "FIXED(2)";
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // --check or --apply
        Path jarPath = Paths.get(args[1]);
        boolean apply = "--apply".equals(mode);

        Set<String> targets = new LinkedHashSet<>();
        Collections.addAll(targets,
            C_SHUFFLE_SCREEN, C_SHUFFLE_SLOT, C_SHUFFLE_WEIGHT, C_ACCESS_SCREEN, C_PLAYER_EDIT,
            C_BOGEY_MENU, C_RADIAL_CYCLE, C_BOGIE_STYLE, C_SALEPOINT_UI,
            C_FUNC_INDEX, C_EXPR_PANEL, C_STRING_PANEL, C_LED_PANEL,
            C_CONDUCTOR, C_NET_TICKER,
            C_COPYCATS_MGR, C_RECIPE_REFL,
            C_CRANK_WHEEL, C_MELTDOWN, C_TRADING_DEPOT, C_CDG_EVENTS, C_TRACK_HL, C_OMNI_REND
        );
        targets.addAll(DIR_VAL_TARGETS.keySet());

        Map<String, byte[]> outMap = new LinkedHashMap<>();
        int unpatched = 0, patched = 0, fixed = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new RuntimeException("Missing entry in JAR: " + entry);
                byte[] b;
                try (InputStream is = zf.getInputStream(ze)) { b = readAll(is); }
                String res = processClass(entry, b, apply, outMap);
                if (res.equals("UNPATCHED")) unpatched++;
                else if (res.equals("PATCHED")) patched++;
                else fixed++;
                System.out.println("  " + res + " " + entry);
            }
        }

        if (!apply) {
            System.out.println("CHECK_SUMMARY total=" + targets.size() + " patched=" + patched + " unpatched=" + unpatched);
            System.exit(unpatched == 0 ? 0 : 1);
        }

        if (outMap.isEmpty()) {
            System.out.println("ALREADY_PATCHED total=" + targets.size());
            return;
        }

        // Write patched classes to dumpDir if args.length >= 3 for JVM verification
        if (args.length >= 3 && !args[2].isEmpty()) {
            Path dumpDir = Paths.get(args[2]);
            Files.createDirectories(dumpDir);
            for (Map.Entry<String, byte[]> e : outMap.entrySet()) {
                Path p = dumpDir.resolve(e.getKey());
                Files.createDirectories(p.getParent());
                Files.write(p, e.getValue());
            }
        }

        // Atomic deterministic JAR rewrite preserving ZIP_STORED for JiJ entries
        Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            List<ZipEntry> entries = new ArrayList<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.startsWith("META-INF/")) {
                    String up = name.toUpperCase(Locale.ROOT);
                    if (up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC")) continue;
                }
                entries.add(ze);
            }
            entries.sort(Comparator.comparing(ZipEntry::getName));
            for (ZipEntry ze : entries) {
                String name = ze.getName();
                byte[] data;
                if (outMap.containsKey(name)) {
                    data = outMap.get(name);
                } else {
                    try (InputStream is = zf.getInputStream(ze)) { data = readAll(is); }
                }
                ZipEntry outZe = new ZipEntry(name);
                outZe.setTime(FIXED_ZIP_TIME);
                boolean stored = ze.getMethod() == ZipEntry.STORED || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"));
                if (stored) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(data.length);
                    outZe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                zos.write(data);
                zos.closeEntry();
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println("PATCHED total=" + targets.size() + " modified=" + fixed + " already=" + patched);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_and_jij(jar_path: Path) -> tuple[str | None, int]:
    bad_jij = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
    return bad, bad_jij


def compile_tool(work_dir: Path) -> tuple[str, str, str]:
    javac, java = find_java_tools()
    asm_jars = find_asm_jars()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "PatchCreateSlice2.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    cls_dir = work_dir / "cls"
    cls_dir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run([javac, "-cp", cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{cls_dir}{os.pathsep}{cp}", cp


def run_tool(java: str, full_cp: str, mode: str, jar: Path, dump_dir: str = "") -> subprocess.CompletedProcess:
    cmd = [java, "-cp", full_cp, "PatchCreateSlice2", mode, str(jar)]
    if dump_dir:
        cmd.append(dump_dir)
    return subprocess.run(cmd, capture_output=True, text=True)


def run_self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="create_s2_st_") as td:
        td_p = Path(td)
        java, full_cp, _ = compile_tool(td_p)

        c1 = td_p / "copy1.jar"
        c2 = td_p / "copy2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r0 = run_tool(java, full_cp, "--check", c1)
        print(f"ST r0 --check rc={r0.returncode}")
        if r0.returncode != 1:
            print(r0.stdout, r0.stderr)

        dump1 = td_p / "dump1"
        r1 = run_tool(java, full_cp, "--apply", c1, str(dump1))
        if r1.returncode != 0:
            raise RuntimeError(f"r1 apply failed:\n{r1.stdout}\n{r1.stderr}")
        print(r1.stdout.strip().splitlines()[-1])

        chk = run_tool(java, full_cp, "--check", c1)
        if chk.returncode != 0:
            raise RuntimeError(f"post-apply check failed:\n{chk.stdout}\n{chk.stderr}")

        h1 = sha256_file(c1)
        r2 = run_tool(java, full_cp, "--apply", c1)
        if r2.returncode != 0:
            raise RuntimeError(f"r2 apply failed:\n{r2.stdout}\n{r2.stderr}")
        h2 = sha256_file(c1)
        idem = (h1 == h2)

        r3 = run_tool(java, full_cp, "--apply", c2)
        if r3.returncode != 0:
            raise RuntimeError(f"r3 apply failed:\n{r3.stdout}\n{r3.stderr}")
        h3 = sha256_file(c2)
        det = (h1 == h3)

        bad, bad_jij = check_zip_and_jij(c1)

        # Negative test: corrupt a target class entry and confirm --apply rejects it
        neg_jar = td_p / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for zi in zin.infolist():
                if zi.filename == "com/agent772/createshufflefilter/screen/BaseShuffleFilterScreen.class":
                    zout.writestr(zi, b"\xCA\xFE\xBA\xBEgarbage")
                else:
                    zout.writestr(zi, zin.read(zi.filename))
        rn = run_tool(java, full_cp, "--apply", neg_jar)
        neg = (rn.returncode != 0)

        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={bad} bad_jij={bad_jij} sha={h1[:16]}")
        if not (idem and det and neg and bad is None and bad_jij == 0):
            raise RuntimeError("SELF_TEST FAILED")


def main() -> int:
    ap = argparse.ArgumentParser(description="Create-Suite Slice 2 OW2 ASM 9.x patcher")
    ap.add_argument("positional_jar", nargs="?", help="Optional positional JAR path")
    ap.add_argument("--jar", default="", help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dump-dir", default="", help="Optional directory to write patched .class files for -Xverify:all")
    args = ap.parse_args()

    jar_path = Path(args.jar or args.positional_jar or DEFAULT_JAR)
    if not jar_path.is_file():
        print(f"JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        run_self_test(jar_path)
        return 0

    if not args.check and not args.apply:
        args.check = True

    with tempfile.TemporaryDirectory(prefix="create_s2_") as td:
        java, full_cp, _ = compile_tool(Path(td))
        mode = "--apply" if args.apply else "--check"
        res = run_tool(java, full_cp, mode, jar_path, args.dump_dir)
        sys.stdout.write(res.stdout)
        sys.stderr.write(res.stderr)
        return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
