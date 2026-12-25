#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave 3 audit patcher for AE2-Suite-26.4.jar.

Fixes 20 proven bugs/warnings across 17 classes + 3 resource JSON files:

SDL3 Mouse Buttons (1=Left, 2=Middle, 3=Right; matches AE2 MEStorageScreen/PatternAccessTermScreen):
1.  com/almostreliable/merequester/client/RequesterTerminalScreen.mouseClicked:
    right-click clear searchField (button == 1 -> 3).
2.  com/extendedae_plus/client/screen/ProviderSelectScreen.mouseClicked:
    right-click clear searchBox AND togglePin (both button == 1 -> 3; previously left-click
    cleared/swallowed focus and hijacked provider selection!).
3.  com/extendedae_plus/client/screen/SuperAssemblerMatrixScreen.mouseClicked:
    right-click clear searchField (button == 1 -> 3).
4.  com/gali/ae2_auto_pattern_upload/client/ProviderSelectScreen.mouseClicked:
    right-click clear searchBox AND togglePin (both button == 1 -> 3).
5.  com/glodblock/github/extendedae/client/gui/GuiAssemblerMatrix.mouseClicked:
    right-click clear searchField (button == 1 -> 3).
6.  com/glodblock/github/extendedae/client/gui/GuiConfigModifier.mouseClicked:
    right-click clear dataInput (button == 1 -> 3).
7.  com/glodblock/github/extendedae/client/gui/GuiExPatternTerminal.mouseClicked:
    right-click clear searchField (button == 1 -> 3).
8.  com/glodblock/github/extendedae/client/gui/GuiModExportBus.mouseClicked:
    right-click clear filterInputs (button == 1 -> 3).
9.  com/glodblock/github/extendedae/client/gui/GuiModStorageBus.mouseClicked:
    right-click clear filterInputs (button == 1 -> 3).
10. com/glodblock/github/extendedae/client/gui/GuiRenamer.mouseClicked:
    right-click clear renameInputs (button == 1 -> 3).
11. com/glodblock/github/extendedae/client/gui/GuiTagExportBus.mouseClicked:
    right-click clear filterInputs & filterInputs2 (both button == 1 -> 3).
12. com/glodblock/github/extendedae/client/gui/GuiTagStorageBus.mouseClicked:
    right-click clear filterInputs & filterInputs2 (both button == 1 -> 3).
13. net/pedroksl/advanced_ae/client/gui/QuantumCrafterTermScreen.mouseClicked:
    right-click clear searchField (button == 1 -> 3).

SDL3 Scancodes & Modifiers (KEY_A=4, KEY_TAB=43, KEY_RIGHT=79, KEY_LEFT=80, MOD_SHIFT=3, MOD_CONTROL=192):
14. com/extendedae_plus/client/screen/RecipeTypeMappingScreen.keyPressed:
    Ctrl+A select-all checked GLFW keyCode==65 (SDL3 F8) & (modifiers&2)!=0 (SDL3 RSHIFT);
    fix to keyCode==4 & (modifiers&192)!=0.
15. com/moakiee/ae2lt/client/hub/DeviceHubScreen.keyPressed:
    Tab/Left/Right tab cycling checked GLFW 258/263/262 & (modifiers&1)!=0;
    fix to SDL3 43/80/79 & (modifiers&3)!=0.

NeoForge 26.4 StackItemAccess cross-item swap bug (#4248):
16. com/moakiee/ae2lt/logic/transfer/FluidTankInteractionHelper.{tryEmptyOne,tryFillOne}:
    ItemAccess.forStack(singleUnit) returns StackItemAccess, whose insert() rejects any
    ItemResource whose item differs from the original stack (breaks bucket <-> filled bucket
    in Crystal Catalyzer & Overload Processing Factory). Replace with a mutable
    SimpleContainer(1) + VanillaContainerWrapper.ofUncached + ItemAccess.forHandlerIndex(..., 0).

Uncapped flood-fill BFS (#4248):
17. com/moakiee/ae2lt/logic/wireless/support/WirelessConnectorTargetHelper.collectTargets(Level,BlockPos,boolean)
    and com/moakiee/ae2lt/network/WirelessConnectorUsePacket.handleProviderConnection:
    cap Integer.MAX_VALUE (2147483647) to 1024.

Assets / Atlases / Lang (#4251):
18. assets/ae2lt/atlases/blocks.json: remove redundant cross-atlas duplicate single entries
    ae2lt:item/high_voltage_lightning and ae2lt:item/extreme_high_voltage_lightning
    (LightningKeyRenderHandler draws from AtlasIds.ITEMS; TeslaCoilCategory reads raw PNG).
19. assets/advanced_ae/models/item/quantum_core.json: fix broken parent
    advanced_ae:block/quantum_core_formed_on -> advanced_ae:block/crafting/quantum_core_formed_on.
20. assets/experiencelib/lang/en_us.json: add missing "fluid.experiencelib.experience": "Fluid Experience".

OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier; preserves ZIP_STORED on META-INF/jarjar/*.jar; atomic rewrite.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, sha256_file, verify_zip_integrity

SDL3_MOUSE_TARGETS: dict[str, int] = {
    "com/almostreliable/merequester/client/RequesterTerminalScreen.class": 1,
    "com/extendedae_plus/client/screen/ProviderSelectScreen.class": 2,
    "com/extendedae_plus/client/screen/SuperAssemblerMatrixScreen.class": 1,
    "com/gali/ae2_auto_pattern_upload/client/ProviderSelectScreen.class": 2,
    "com/glodblock/github/extendedae/client/gui/GuiAssemblerMatrix.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiConfigModifier.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiExPatternTerminal.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiModExportBus.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiModStorageBus.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiRenamer.class": 1,
    "com/glodblock/github/extendedae/client/gui/GuiTagExportBus.class": 2,
    "com/glodblock/github/extendedae/client/gui/GuiTagStorageBus.class": 2,
    "net/pedroksl/advanced_ae/client/gui/QuantumCrafterTermScreen.class": 1,
}

CLASS_TARGETS: tuple[str, ...] = (
    *sorted(SDL3_MOUSE_TARGETS.keys()),
    "com/extendedae_plus/client/screen/RecipeTypeMappingScreen.class",
    "com/moakiee/ae2lt/client/hub/DeviceHubScreen.class",
    "com/moakiee/ae2lt/logic/transfer/FluidTankInteractionHelper.class",
    "com/moakiee/ae2lt/logic/wireless/support/WirelessConnectorTargetHelper.class",
    "com/moakiee/ae2lt/network/WirelessConnectorUsePacket.class",
)

ATLAS_ENTRY = "assets/ae2lt/atlases/blocks.json"
DUP_ATLAS_RESOURCES = {
    "ae2lt:item/high_voltage_lightning",
    "ae2lt:item/extreme_high_voltage_lightning",
}
QUANTUM_CORE_MODEL = "assets/advanced_ae/models/item/quantum_core.json"
EXPERIENCELIB_LANG = "assets/experiencelib/lang/en_us.json"

PATCHER_JAVA = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Ae2SuiteW3Patcher {
    private static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    private static final String KEY_EVENT = "net/minecraft/client/input/KeyEvent";
    private static final String MOUSE_CLICKED_DESC = "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z";
    private static final String KEY_PRESSED_DESC = "(Lnet/minecraft/client/input/KeyEvent;)Z";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String ITEM_ACCESS_DESC = "Lnet/neoforged/neoforge/transfer/access/ItemAccess;";
    private static final String ITEM_STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    private static final String MUTABLE_HELPER = "oalgo$mutableStackAccess";
    private static final String MUTABLE_HELPER_DESC = "(" + ITEM_STACK_DESC + ")" + ITEM_ACCESS_DESC;
    private static final String BFS_OWNER = "com/moakiee/ae2lt/logic/wireless/support/WirelessConnectorTargetHelper";
    private static final String BFS_HELPER_DESC = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ZI)Ljava/util/Set;";
    private static final String BFS_PRED_DESC = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ZILjava/util/function/Predicate;)Ljava/util/Set;";
    private static final int BFS_CAP = 1024;

    private static final Map<String, Integer> MOUSE_TARGETS = Map.ofEntries(
        Map.entry("com/almostreliable/merequester/client/RequesterTerminalScreen", 1),
        Map.entry("com/extendedae_plus/client/screen/ProviderSelectScreen", 2),
        Map.entry("com/extendedae_plus/client/screen/SuperAssemblerMatrixScreen", 1),
        Map.entry("com/gali/ae2_auto_pattern_upload/client/ProviderSelectScreen", 2),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiAssemblerMatrix", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiConfigModifier", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiExPatternTerminal", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiModExportBus", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiModStorageBus", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiRenamer", 1),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiTagExportBus", 2),
        Map.entry("com/glodblock/github/extendedae/client/gui/GuiTagStorageBus", 2),
        Map.entry("net/pedroksl/advanced_ae/client/gui/QuantumCrafterTermScreen", 1)
    );

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String entry = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : null;
        String internal = entry.endsWith(".class") ? entry.substring(0, entry.length() - 6) : entry;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int[] res = dispatch(internal, cn, "apply".equals(mode));
        int unpatched = res[0];
        int patched = res[1];
        if ("check".equals(mode)) {
            if (unpatched == 0 && patched > 0) {
                System.out.println("PATCHED:" + internal);
                System.exit(0);
            } else if (unpatched > 0) {
                System.out.println("UNPATCHED:" + internal + " (old=" + unpatched + ",new=" + patched + ")");
                System.exit(1);
            } else {
                System.err.println("ERROR: unexpected state for " + internal + " (old=" + unpatched + ",new=" + patched + ")");
                System.exit(2);
            }
        }

        if (unpatched == 0) {
            System.out.println("NOOP:" + internal);
            if (outPath != null) {
                Files.write(outPath, raw);
            }
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(check.name, m);
        }

        if (outPath != null) {
            Files.write(outPath, out);
        }
        System.out.println("PATCHED_OK:" + internal);
    }

    private static int[] dispatch(String internal, ClassNode cn, boolean apply) {
        if (MOUSE_TARGETS.containsKey(internal)) {
            return patchMouseClicked(cn, MOUSE_TARGETS.get(internal), apply);
        }
        return switch (internal) {
            case "com/extendedae_plus/client/screen/RecipeTypeMappingScreen" -> patchRecipeTypeMappingKeys(cn, apply);
            case "com/moakiee/ae2lt/client/hub/DeviceHubScreen" -> patchDeviceHubKeys(cn, apply);
            case "com/moakiee/ae2lt/logic/transfer/FluidTankInteractionHelper" -> patchFluidTankAccess(cn, apply);
            case BFS_OWNER -> patchBfsHelper(cn, apply);
            case "com/moakiee/ae2lt/network/WirelessConnectorUsePacket" -> patchBfsPacket(cn, apply);
            default -> throw new IllegalArgumentException("Unknown target: " + internal);
        };
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int[] patchMouseClicked(ClassNode cn, int expectedCount, boolean apply) {
        MethodNode mn = requireMethod(cn, "mouseClicked", MOUSE_CLICKED_DESC);
        Set<Integer> buttonLocals = new HashSet<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && MBE.equals(mi.owner) && "button".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    buttonLocals.add(vi.var);
                }
            }
        }
        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean isBtnSource = false;
            if (n instanceof MethodInsnNode mi && MBE.equals(mi.owner) && "button".equals(mi.name) && "()I".equals(mi.desc)) {
                isBtnSource = true;
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && buttonLocals.contains(vi.var)) {
                isBtnSource = true;
            }
            if (!isBtnSource) {
                continue;
            }
            AbstractInsnNode cst = nextReal(n);
            AbstractInsnNode jmp = nextReal(cst);
            if (cst != null && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                if (cst.getOpcode() == Opcodes.ICONST_1) {
                    oldHits++;
                    if (apply) {
                        mn.instructions.set(cst, new InsnNode(Opcodes.ICONST_3));
                    }
                } else if (cst.getOpcode() == Opcodes.ICONST_3) {
                    newHits++;
                }
            }
        }
        if (oldHits + newHits != expectedCount) {
            throw new IllegalStateException(
                cn.name + ".mouseClicked button checks mismatch: old=" + oldHits + " new=" + newHits + " expected=" + expectedCount
            );
        }
        return new int[]{oldHits, newHits};
    }

    private static int[] patchRecipeTypeMappingKeys(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "keyPressed", KEY_PRESSED_DESC);
        int oldHits = 0;
        int newHits = 0;
        Set<Integer> keyLocals = new HashSet<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && KEY_EVENT.equals(mi.owner) && "key".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    keyLocals.add(vi.var);
                }
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && keyLocals.contains(vi.var)) {
                AbstractInsnNode cst = nextReal(vi);
                AbstractInsnNode jmp = nextReal(cst);
                if (cst != null && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    if (cst instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 65) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new InsnNode(Opcodes.ICONST_4));
                        }
                    } else if (cst.getOpcode() == Opcodes.ICONST_4) {
                        newHits++;
                    }
                }
            } else if (n instanceof MethodInsnNode mi && KEY_EVENT.equals(mi.owner) && "modifiers".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode cst = nextReal(mi);
                AbstractInsnNode andInsn = nextReal(cst);
                if (cst != null && andInsn != null && andInsn.getOpcode() == Opcodes.IAND) {
                    if (cst.getOpcode() == Opcodes.ICONST_2) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new IntInsnNode(Opcodes.SIPUSH, 192));
                        }
                    } else if (cst instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 192) {
                        newHits++;
                    }
                }
            }
        }
        if (oldHits + newHits != 2) {
            throw new IllegalStateException("RecipeTypeMappingScreen.keyPressed mismatch: old=" + oldHits + " new=" + newHits);
        }
        return new int[]{oldHits, newHits};
    }

    private static int[] patchDeviceHubKeys(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "keyPressed", KEY_PRESSED_DESC);
        Set<Integer> keyLocals = new HashSet<>();
        Set<Integer> modLocals = new HashSet<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && KEY_EVENT.equals(mi.owner) && "()I".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    if ("key".equals(mi.name)) {
                        keyLocals.add(vi.var);
                    } else if ("modifiers".equals(mi.name)) {
                        modLocals.add(vi.var);
                    }
                }
            }
        }
        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && keyLocals.contains(vi.var)) {
                AbstractInsnNode cst = nextReal(vi);
                AbstractInsnNode jmp = nextReal(cst);
                if (cst instanceof IntInsnNode ii && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 258) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new IntInsnNode(Opcodes.BIPUSH, 43));
                        }
                    } else if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 263) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new IntInsnNode(Opcodes.BIPUSH, 80));
                        }
                    } else if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 262) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new IntInsnNode(Opcodes.BIPUSH, 79));
                        }
                    } else if (ii.getOpcode() == Opcodes.BIPUSH && (ii.operand == 43 || ii.operand == 80 || ii.operand == 79)) {
                        newHits++;
                    }
                }
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && modLocals.contains(vi.var)) {
                AbstractInsnNode cst = nextReal(vi);
                AbstractInsnNode andInsn = nextReal(cst);
                if (cst != null && andInsn != null && andInsn.getOpcode() == Opcodes.IAND) {
                    if (cst.getOpcode() == Opcodes.ICONST_1) {
                        oldHits++;
                        if (apply) {
                            mn.instructions.set(cst, new InsnNode(Opcodes.ICONST_3));
                        }
                    } else if (cst.getOpcode() == Opcodes.ICONST_3) {
                        newHits++;
                    }
                }
            }
        }
        if (oldHits + newHits != 4) {
            throw new IllegalStateException("DeviceHubScreen.keyPressed mismatch: old=" + oldHits + " new=" + newHits);
        }
        return new int[]{oldHits, newHits};
    }

    private static int[] patchFluidTankAccess(ClassNode cn, boolean apply) {
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (MUTABLE_HELPER.equals(m.name) && MUTABLE_HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
                break;
            }
        }
        int oldHits = 0;
        int newHits = 0;
        String[] targetMethods = {"tryEmptyOne", "tryFillOne"};
        for (String name : targetMethods) {
            MethodNode found = null;
            for (MethodNode m : cn.methods) {
                if (name.equals(m.name) && m.desc.endsWith(")" + ITEM_STACK_DESC)) {
                    found = m;
                    break;
                }
            }
            if (found == null) {
                throw new IllegalStateException("Missing method " + cn.name + "." + name);
            }
            for (AbstractInsnNode n = found.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                    if (ITEM_ACCESS.equals(mi.owner) && "forStack".equals(mi.name) && MUTABLE_HELPER_DESC.equals(mi.desc)) {
                        oldHits++;
                        if (apply) {
                            found.instructions.set(
                                mi,
                                new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MUTABLE_HELPER, MUTABLE_HELPER_DESC, false)
                            );
                        }
                    } else if (cn.name.equals(mi.owner) && MUTABLE_HELPER.equals(mi.name) && MUTABLE_HELPER_DESC.equals(mi.desc)) {
                        newHits++;
                    }
                }
            }
        }
        if (oldHits + newHits != 2) {
            throw new IllegalStateException("FluidTankInteractionHelper mismatch: old=" + oldHits + " new=" + newHits);
        }
        if (apply && !hasHelper) {
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MUTABLE_HELPER, MUTABLE_HELPER_DESC, null, null);
            InsnList il = helper.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/SimpleContainer"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/SimpleContainer", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/SimpleContainer", "setItem", "(I" + ITEM_STACK_DESC + ")V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper",
                "ofUncached",
                "(Lnet/minecraft/world/Container;)Lnet/neoforged/neoforge/transfer/ResourceHandler;",
                false
            ));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                ITEM_ACCESS,
                "forHandlerIndex",
                "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)" + ITEM_ACCESS_DESC,
                true
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }
        return new int[]{oldHits, (hasHelper && newHits == 2) ? 2 : 0};
    }

    private static int[] patchBfsCall(ClassNode cn, String methodName, String methodDesc, String callDesc, boolean apply) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && BFS_OWNER.equals(mi.owner) && "collectTargets".equals(mi.name) && callDesc.equals(mi.desc)) {
                // Find the LDC 2147483647 or SIPUSH 1024 argument right before invoke (or before predicate lambda for 5-arg call).
                AbstractInsnNode scan = mi.getPrevious();
                while (scan != null && scan.getOpcode() < 0) {
                    scan = scan.getPrevious();
                }
                if (callDesc.equals(BFS_PRED_DESC)) {
                    // 5th arg is invokedynamic lambda; step back one real insn (aload/invoke) if needed until reaching int const.
                    for (int k = 0; k < 6 && scan != null; k++) {
                        if ((scan instanceof LdcInsnNode l && Integer.valueOf(Integer.MAX_VALUE).equals(l.cst))
                            || (scan instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == BFS_CAP)) {
                            break;
                        }
                        scan = scan.getPrevious();
                        while (scan != null && scan.getOpcode() < 0) {
                            scan = scan.getPrevious();
                        }
                    }
                }
                if (scan instanceof LdcInsnNode l && Integer.valueOf(Integer.MAX_VALUE).equals(l.cst)) {
                    oldHits++;
                    if (apply) {
                        mn.instructions.set(scan, new IntInsnNode(Opcodes.SIPUSH, BFS_CAP));
                    }
                } else if (scan instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == BFS_CAP) {
                    newHits++;
                }
            }
        }
        if (oldHits + newHits != 1) {
            throw new IllegalStateException(cn.name + "." + methodName + " BFS cap mismatch: old=" + oldHits + " new=" + newHits);
        }
        return new int[]{oldHits, newHits};
    }

    private static int[] patchBfsHelper(ClassNode cn, boolean apply) {
        return patchBfsCall(
            cn,
            "collectTargets",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Z)Ljava/util/Set;",
            BFS_HELPER_DESC,
            apply
        );
    }

    private static int[] patchBfsPacket(ClassNode cn, boolean apply) {
        return patchBfsCall(
            cn,
            "handleProviderConnection",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)V",
            BFS_PRED_DESC,
            apply
        );
    }
}
"""


def _compile_patcher(td: Path, asm_jars: list[str]) -> Path:
    javac = find_java_tool("javac")
    pdir = td / "patcher"
    pdir.mkdir(parents=True, exist_ok=True)
    src = pdir / "Ae2SuiteW3Patcher.java"
    src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    sep = ";" if sys.platform == "win32" else ":"
    subprocess.run([javac, "--release", "25", "-cp", sep.join(asm_jars), "-d", str(pdir), str(src)], check=True)
    return pdir


def _run_java(mode: str, entry: str, in_cls: Path, out_cls: Path | None, pdir: Path, asm_jars: list[str]) -> subprocess.CompletedProcess[str]:
    java_bin = find_java_tool("java")
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [java_bin, "-cp", sep.join([str(pdir), *asm_jars]), "Ae2SuiteW3Patcher", mode, entry, str(in_cls)]
    if out_cls is not None:
        cmd.append(str(out_cls))
    return subprocess.run(cmd, capture_output=True, text=True)


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def _transform_json_bytes(entry: str, raw: bytes) -> tuple[str, bytes | None]:
    """Return (status, new_bytes_or_none) where status is 'PATCHED', 'UNPATCHED', or 'ERROR'."""
    if entry == ATLAS_ENTRY:
        obj = json.loads(raw.decode("utf-8"))
        sources = obj.get("sources")
        if not isinstance(sources, list):
            return ("ERROR", None)
        filtered = [
            s for s in sources
            if not (isinstance(s, dict) and s.get("type") in ("minecraft:single", "single") and s.get("resource") in DUP_ATLAS_RESOURCES)
        ]
        if len(filtered) == len(sources):
            return ("PATCHED", None)
        if len(sources) - len(filtered) != 2:
            return ("ERROR", None)
        obj["sources"] = filtered
        return ("UNPATCHED", (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    if entry == QUANTUM_CORE_MODEL:
        obj = json.loads(raw.decode("utf-8"))
        parent = obj.get("parent")
        if parent == "advanced_ae:block/crafting/quantum_core_formed_on":
            return ("PATCHED", None)
        if parent != "advanced_ae:block/quantum_core_formed_on":
            return ("ERROR", None)
        obj["parent"] = "advanced_ae:block/crafting/quantum_core_formed_on"
        return ("UNPATCHED", (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    if entry == EXPERIENCELIB_LANG:
        obj = json.loads(raw.decode("utf-8"))
        if obj.get("fluid.experiencelib.experience") == "Fluid Experience":
            return ("PATCHED", None)
        if "fluid.experiencelib.experience" in obj:
            return ("ERROR", None)
        obj["fluid.experiencelib.experience"] = "Fluid Experience"
        ordered = dict(sorted(obj.items()))
        return ("UNPATCHED", (json.dumps(ordered, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    raise ValueError(f"Unknown JSON entry: {entry}")


def _check_jar(jar_path: Path) -> int:
    asm_jars = find_asm_paths()
    unpatched: list[str] = []
    errors: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in (*CLASS_TARGETS, ATLAS_ENTRY, QUANTUM_CORE_MODEL, EXPERIENCELIB_LANG):
            if entry not in names:
                errors.append(f"MISSING:{entry}")
        if errors:
            print("ERROR: " + ", ".join(errors), file=sys.stderr)
            return 2

        for jentry in (ATLAS_ENTRY, QUANTUM_CORE_MODEL, EXPERIENCELIB_LANG):
            st, _ = _transform_json_bytes(jentry, zf.read(jentry))
            if st == "UNPATCHED":
                unpatched.append(jentry)
            elif st == "ERROR":
                errors.append(f"BAD_JSON:{jentry}")

        with tempfile.TemporaryDirectory() as td_str:
            td = Path(td_str)
            pdir = _compile_patcher(td, asm_jars)
            for centry in CLASS_TARGETS:
                in_cls = td / "in.class"
                in_cls.write_bytes(zf.read(centry))
                res = _run_java("check", centry, in_cls, None, pdir, asm_jars)
                if res.returncode == 0:
                    continue
                if res.returncode == 1:
                    unpatched.append(centry)
                else:
                    errors.append(f"{centry}: {(res.stdout + res.stderr).strip()}")

    if errors:
        print("ERROR:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 2
    if unpatched:
        print(f"UNPATCHED ({len(unpatched)}): " + ", ".join(unpatched))
        return 1
    print(f"ALREADY_PATCHED: {jar_path.name} ({len(CLASS_TARGETS)} classes + 3 JSONs)")
    return 0


def _apply_jar(jar_path: Path) -> int:
    asm_jars = find_asm_paths()
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in (*CLASS_TARGETS, ATLAS_ENTRY, QUANTUM_CORE_MODEL, EXPERIENCELIB_LANG):
            if entry not in names:
                print(f"ERROR: Missing {entry} in {jar_path}", file=sys.stderr)
                return 2

        for jentry in (ATLAS_ENTRY, QUANTUM_CORE_MODEL, EXPERIENCELIB_LANG):
            st, new_bytes = _transform_json_bytes(jentry, zf.read(jentry))
            if st == "ERROR":
                print(f"ERROR: Unexpected JSON state in {jentry}", file=sys.stderr)
                return 2
            if st == "UNPATCHED" and new_bytes is not None:
                replacements[jentry] = new_bytes

        with tempfile.TemporaryDirectory() as td_str:
            td = Path(td_str)
            pdir = _compile_patcher(td, asm_jars)
            for centry in CLASS_TARGETS:
                in_cls = td / "in.class"
                out_cls = td / "out.class"
                in_cls.write_bytes(zf.read(centry))
                if out_cls.exists():
                    out_cls.unlink()
                res = _run_java("apply", centry, in_cls, out_cls, pdir, asm_jars)
                if res.returncode != 0:
                    print(f"ERROR patching {centry}: {(res.stdout + res.stderr).strip()}", file=sys.stderr)
                    return res.returncode
                out_txt = res.stdout.strip()
                if not out_txt.startswith("NOOP:"):
                    replacements[centry] = out_cls.read_bytes()

    if not replacements:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {fn}")
                    seen.add(fn)
                    ni = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                        ni.compress_type = zipfile.ZIP_STORED
                    elif info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        ni.compress_type = zipfile.ZIP_STORED
                    else:
                        ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = info.external_attr
                    ni.internal_attr = info.internal_attr
                    ni.create_system = info.create_system
                    ni.comment = info.comment
                    ni.extra = info.extra
                    zout.writestr(ni, replacements[fn] if fn in replacements else zin.read(fn))
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    except BaseException:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass
        raise

    print(f"PATCHED: {jar_path.name} ({len(replacements)} entries, sha256={sha256_file(jar_path)})")
    return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        work_a = td / "a.jar"
        work_b = td / "b.jar"
        shutil.copy2(jar_path, work_a)
        shutil.copy2(jar_path, work_b)

        rc_a1 = _apply_jar(work_a)
        if rc_a1 != 0:
            return rc_a1
        sha_a1 = sha256_file(work_a)

        rc_chk = _check_jar(work_a)
        rc_a2 = _apply_jar(work_a)
        sha_a2 = sha256_file(work_a)

        rc_b = _apply_jar(work_b)
        sha_b = sha256_file(work_b)

        # Negative test: corrupt a target jar by dropping one required entry.
        neg = td / "neg.jar"
        with zipfile.ZipFile(work_a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != "com/almostreliable/merequester/client/RequesterTerminalScreen.class":
                    zout.writestr(info, zin.read(info.filename))
        rc_neg = _check_jar(neg)

        with zipfile.ZipFile(work_a, "r") as zf:
            names = zf.namelist()
            tz = zf.testzip()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij(work_a)

        idem = rc_chk == 0 and rc_a2 == 0 and sha_a1 == sha_a2
        det = rc_b == 0 and sha_a1 == sha_b
        neg_ok = rc_neg == 2
        print(f"IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and bad_jij == 0) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 3 AE2-Suite-26.4.jar audit patcher")
    parser.add_argument("--jar", type=Path, required=True, help="Path to AE2-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Check whether already patched")
    parser.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and negative tests on temp copies")
    args = parser.parse_args()

    if args.self_test:
        return _self_test(args.jar)
    if args.check:
        return _check_jar(args.jar)
    return _apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
