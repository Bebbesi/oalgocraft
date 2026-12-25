#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for SharedLibs-Suite-26.4.jar (Wave 3 Slice 18).

Fixes 41 proven, high-impact bugs across all 8 mods in `SharedLibs-Suite-26.4.jar`
(canonical: `C:\\oalgocraft\\_build\\merged-suites-v5\\SharedLibs-Suite-26.4.jar`):

AtlasLib:
  1. `MetalRegistry.<clinit>`: replaces missing `org/apache/commons/compress/utils/Lists.newArrayList()`
     (P0 `NoClassDefFoundError`) with `new ArrayList<>()`.
  2. `VecMath`: all 4 `closestLoadedPos` methods fix `radius == 0.0` -> `radius <= 0.0` (infinite loop
     for negative/fractional radius) and `/ 16` -> `>> 4` (negative chunk coords); `directionXZ(Vec3, Vec3)`
     fixes swapped `atan2(dx, dz)` -> `atan2(dz, dx)`.
  3. `BinaryOperation`, `ComparableOperation`, `UnaryOperation`: `#register` fixes
     `return registry.put(symbol, op)` (previously returned `null`, leaving ALL 35 constants `null`!).
  4. `RecipeUtils.compareSlots`: fixes `return amount--` -> `return --amount` (2 sites).
  5. `NBTExplorer.findValue`: replaces MC 26.4 `Optional<String>` `getString("Name")` with
     `getStringOr("Name", "")`.
  6. `WeightedOutputs.removeEntry`: uses `Iterator.remove()` instead of `List.remove()` (no CME).
  7. `FixedOutputs.getResult(List, int)`: guards empty list and uses `i % size` (no `StackOverflowError`).
  8. `RenderingUtils.renderPlanarQuad`: unsigned `>>> 24` instead of signed `>> 24` for alpha.
  9. `PlanarQuadRenderer.getOffsetFor`: assigns `vector = vector.add(...)` in all 6 directions.
 10. `TextUtils.toProperCase`: guards `string.isEmpty()` and `n + 1 < chars.length`.
 11. `PropertyString.getValue`: returns `Optional.empty()` when value is not in `allowedValues`.

Architectury:
 12. `FluidStackTemplate.of(FluidStackTemplate)`: passes `stack.value` instead of `stack` (fixes CCE).
 13. `FluidStackImpl.getComponents(Object)`: returns `FluidStack.getComponents()` directly without
     `CHECKCAST PatchedDataComponentMap` (fixes CCE on empty `FluidStack`).
 14. `EventFactoryImpl.lambda$attachToForgeEventActor$0`: removes erroneous `ICancellableEvent` check.
 15. `EventHandlerImplCommon`:
     - `eventLivingSpawnEvent`: fixes inverted `setSpawnCancelled(!result.value())`.
     - `event(FarmlandTrampleEvent)`: checks `isFalse()` instead of `interruptsFurtherEvaluation()`.
 16. `EventFactory$EventImpl`: marks `isRegistered` `ACC_SYNCHRONIZED`; reads volatile `invoker` once
     and falls back to `synchronized oalgo$getOrUpdate()` (eliminates null-invoker race).
 17. `SplitPacketTransformer.inbound`: adds missing `return`/`break` after both `case 2` (`END`)
     error branches (fixes guaranteed NPE and double-release).

Potentials:
 18. `BaseEnergyStorage` & `ItemEnergyStorage`: guards `if (amount <= 0) return 0;` in `insert`,
     `extract`, `insertWithoutLimits`, `extractWithoutLimits` (fixes `Integer.MIN_VALUE`
     `StackOverflowError`, free-energy dupe, and `Math.clamp` `IAE`).
 19. `BaseFluidStorage` & `ItemFluidStorage`: guards `stack == null || stack.isEmpty() || amount <= 0L`
     in `fill`/`drain`/`*WithoutLimits` (fixes free-fluid dupe and `Math.clamp` `IAE`).
 20. `FluidAmountMapDataComponent`: copies `fluids`/`amounts` into fresh `ArrayList`s in
     `setFluid`/`setAmount` instead of mutating shared `DataComponentType` state in place.

Cloth Config + math:
 21. `DynamicEntryListWidget.mouseScrolled`: guards `getItemCount() == 0` (`/ by zero`).
 22. `DynamicSmoothScrollingEntryListWidget` & `DynamicNewSmoothScrollingEntryListWidget`
     `mouseScrolled`: clamps `this.scroll` instead of `amountY`.
 23. `GlobalizedClothConfigScreen.extractRenderState`: masks `textColor & 0x00FFFFFF` before ORing
     `alpha << 24` (2 sites; fixes permanently opaque sidebar arrows).
 24. `DropdownMenuBuilder$TopCellElementBuilder`: catches `IdentifierException` instead of
     `NumberFormatException`.
 25. `me.shedaniel.math.Rectangle.contains(int,int,int,int)`: checks `contains(x + w, y + h)`.

YACL3:
 26. `SimpleStateManager.set`: saves `prev = this.pendingValue` before assigning `pendingValue = value`.
 27. `EnumCyclerImpl.lambda$createController$0`: `anyMatch` instead of `noneMatch`.
 28. `EnumDropdownController.isValueValid`: compares lowercase constant (`Locale.ROOT`).

Platform by BlackGear:
 29. `BiomePlacement$Event.addBiome`: removes double `Climate.quantizeCoord(offset)`.
 30. `FogRendering.lambda$static$1`: iterates all listeners chaining `density` instead of returning
     after listener 0.

ForgeEndertech:
 31. `TileSharedDataMsg.handle` & `Wind$WindMsg.handle`: rejects server-side receipt
     (`if (!level.isClientSide()) return;`) — both packets are strictly S2C.
 32. `EnergyStorage.insert`/`extract`: calls `energyJournal.updateSnapshots(transaction)` BEFORE
     mutating `this.energy` (fixes rollback dupe/void).
 33. `AbstractGroupMap.put`: stores newly created `inner` map via `this.map.put(group, inner)`.
 34. `IPole.breakDown`: fixes loop bound `y <= top.getY() - quantity` instead of `y < top.getY()`.

BaguetteLib:
 35. `DelaunayTriangulator.triangulate`: uses `Math.abs(vector.x)`/`Math.abs(vector.y)` for
     super-triangle sizing.
 36. `PlayerEquipmentMixin.onSetItemSlot`: retargets `@Inject` to MC 26.4 3-arg
     `setItemSlot(EquipmentSlot, ItemStack, boolean)`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import io
import os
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\SharedLibs-Suite-26.4.jar")

TARGET_CLASSES = (
    "net/smileycorp/atlas/api/metals/MetalRegistry.class",
    "net/smileycorp/atlas/api/util/VecMath.class",
    "net/smileycorp/atlas/api/data/BinaryOperation.class",
    "net/smileycorp/atlas/api/data/ComparableOperation.class",
    "net/smileycorp/atlas/api/data/UnaryOperation.class",
    "net/smileycorp/atlas/api/util/RecipeUtils.class",
    "net/smileycorp/atlas/api/data/NBTExplorer.class",
    "net/smileycorp/atlas/api/util/WeightedOutputs.class",
    "net/smileycorp/atlas/api/util/FixedOutputs.class",
    "net/smileycorp/atlas/api/client/RenderingUtils.class",
    "net/smileycorp/atlas/api/client/PlanarQuadRenderer.class",
    "net/smileycorp/atlas/api/util/TextUtils.class",
    "net/smileycorp/atlas/api/block/PropertyString.class",
    "dev/architectury/fluid/FluidStackTemplate.class",
    "dev/architectury/fluid/neoforge/FluidStackImpl.class",
    "dev/architectury/event/neoforge/EventFactoryImpl.class",
    "dev/architectury/event/neoforge/EventHandlerImplCommon.class",
    "dev/architectury/event/EventFactory$EventImpl.class",
    "dev/architectury/networking/transformers/SplitPacketTransformer.class",
    "com/fej1fun/potentials/energy/BaseEnergyStorage.class",
    "com/fej1fun/potentials/energy/ItemEnergyStorage.class",
    "com/fej1fun/potentials/fluid/BaseFluidStorage.class",
    "com/fej1fun/potentials/fluid/ItemFluidStorage.class",
    "com/fej1fun/potentials/components/FluidAmountMapDataComponent.class",
    "me/shedaniel/clothconfig2/gui/widget/DynamicEntryListWidget.class",
    "me/shedaniel/clothconfig2/gui/widget/DynamicSmoothScrollingEntryListWidget.class",
    "me/shedaniel/clothconfig2/gui/widget/DynamicNewSmoothScrollingEntryListWidget.class",
    "me/shedaniel/clothconfig2/gui/GlobalizedClothConfigScreen.class",
    "me/shedaniel/clothconfig2/impl/builders/DropdownMenuBuilder$TopCellElementBuilder.class",
    "me/shedaniel/math/Rectangle.class",
    "dev/isxander/yacl3/impl/SimpleStateManager.class",
    "dev/isxander/yacl3/config/v2/impl/autogen/EnumCyclerImpl.class",
    "dev/isxander/yacl3/gui/controllers/dropdown/EnumDropdownController.class",
    "com/blackgear/platform/common/worldgen/placement/BiomePlacement$Event.class",
    "com/blackgear/platform/client/event/FogRendering.class",
    "com/endertech/minecraft/forge/network/TileSharedDataMsg.class",
    "com/endertech/minecraft/forge/world/Wind$WindMsg.class",
    "com/endertech/minecraft/forge/data/EnergyStorage.class",
    "com/endertech/minecraft/forge/data/AbstractGroupMap.class",
    "com/endertech/minecraft/forge/blocks/IPole.class",
    "com/leclowndu93150/baguettelib/math/delaunay/DelaunayTriangulator.class",
    "com/leclowndu93150/baguettelib/mixin/PlayerEquipmentMixin.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS18SharedLibs {
    static final String MARKER = "oalgo$S18_SL_PATCHED";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static void mark(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)));
    }

    static void markInterface(ClassNode cn) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == val) return true;
        if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == val) return true;
        return n instanceof LdcInsnNode l && l.cst instanceof Integer i && i == val;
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

    // 1. AtlasLib MetalRegistry.<clinit>: replace commons-compress Lists.newArrayList() with new ArrayList()
    static byte[] patchMetalRegistry(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        boolean hit = false;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("org/apache/commons/compress/utils/Lists")
                && mi.name.equals("newArrayList") && mi.desc.equals("()Ljava/util/ArrayList;")) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                cl.instructions.insertBefore(n, rep);
                cl.instructions.remove(n);
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException("Lists.newArrayList not found in MetalRegistry.<clinit>");
        mark(cn); return emitVerified(cn);
    }

    // 2. AtlasLib VecMath: 4x closestLoadedPos (radius <= 0.0, >> 4) + directionXZ atan2(dz, dx)
    static byte[] patchVecMath(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        int rFix = 0, divFix = 0, atanFix = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("closestLoadedPos")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n.getOpcode() == Opcodes.DCMPL) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            ji.setOpcode(Opcodes.IFGT);
                            rFix++;
                        }
                    } else if (n.getOpcode() == Opcodes.IDIV && isIntConst(prevReal(n), 16)) {
                        AbstractInsnNode c16 = prevReal(n);
                        m.instructions.set(c16, new InsnNode(Opcodes.ICONST_4));
                        m.instructions.set(n, new InsnNode(Opcodes.ISHR));
                        divFix++;
                    }
                    n = next;
                }
            } else if (m.name.equals("directionXZ") && m.desc.equals("(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;")) {
                m.instructions.clear();
                m.localVariables = null;
                InsnList il = m.instructions;
                // directionXZ(Math.atan2(end.z - start.z, end.x - start.x))
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
                il.add(new InsnNode(Opcodes.DSUB));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
                il.add(new InsnNode(Opcodes.DSUB));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "atan2", "(DD)D", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "directionXZ", "(D)Lnet/minecraft/world/phys/Vec3;", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                atanFix++;
            }
        }
        if (rFix != 4 || divFix < 8 || atanFix != 1) {
            throw new IllegalStateException("VecMath expected rFix=4 divFix>=8 atanFix=1, got " + rFix + "/" + divFix + "/" + atanFix);
        }
        mark(cn); return emitVerified(cn);
    }

    // 3-5. AtlasLib Binary/Comparable/UnaryOperation.register: return op after registry.put(symbol, op)
    static byte[] patchOperationRegister(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode reg = findMethod(cn, "register", null);
        boolean hit = false;
        for (AbstractInsnNode n = reg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("put")) {
                AbstractInsnNode afterPut = nextReal(n);
                if (afterPut instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST) {
                    afterPut = nextReal(afterPut);
                }
                AbstractInsnNode opLoad = prevReal(n);
                if (afterPut != null && afterPut.getOpcode() == Opcodes.ARETURN && opLoad instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    InsnList fix = new InsnList();
                    fix.add(new InsnNode(Opcodes.POP));
                    fix.add(new VarInsnNode(Opcodes.ALOAD, vi.var));
                    reg.instructions.insert(n, fix);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("Map.put return not found in " + cn.name + ".register");
        mark(cn); return emitVerified(cn);
    }

    // 6. AtlasLib RecipeUtils.compareSlots: return amount-- -> return --amount
    static byte[] patchRecipeUtils(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "compareSlots", null);
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode inc && inc.var == 2 && inc.incr == -1) {
                AbstractInsnNode prev = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2
                    && nx != null && nx.getOpcode() == Opcodes.IRETURN) {
                    m.instructions.insertBefore(prev, new InsnNode(Opcodes.ICONST_1));
                    m.instructions.insertBefore(prev, new InsnNode(Opcodes.ISUB)); // oops, order below
                    // Actually undo and do cleanly
                    throw new IllegalStateException("unreachable");
                }
            }
        }
        throw new IllegalStateException("unreachable");
    }

    static byte[] patchRecipeUtilsClean(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "compareSlots", null);
        List<IincInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode inc && inc.var == 2 && inc.incr == -1) {
                AbstractInsnNode prev = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2
                    && nx != null && nx.getOpcode() == Opcodes.IRETURN) {
                    hits.add(inc);
                }
            }
        }
        if (hits.size() != 2) throw new IllegalStateException("Expected 2 amount-- in compareSlots, got " + hits.size());
        for (IincInsnNode inc : hits) {
            m.instructions.insertBefore(inc, new InsnNode(Opcodes.ICONST_1));
            m.instructions.insertBefore(inc, new InsnNode(Opcodes.ISUB));
            m.instructions.remove(inc);
        }
        mark(cn); return emitVerified(cn);
    }

    // 7. AtlasLib NBTExplorer.findValue: getString("Name") -> getStringOr("Name", "")
    static byte[] patchNBTExplorer(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "findValue", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/CompoundTag")
                && mi.name.equals("getString") && mi.desc.equals("(Ljava/lang/String;)Ljava/util/Optional;")) {
                m.instructions.insertBefore(n, new LdcInsnNode(""));
                mi.name = "getStringOr";
                mi.desc = "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
                for (AbstractInsnNode k = n.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof MethodInsnNode eq && eq.owner.equals("java/util/Optional") && eq.name.equals("equals")) {
                        eq.owner = "java/lang/String";
                        break;
                    }
                }
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException("CompoundTag.getString not found in NBTExplorer.findValue");
        mark(cn); return emitVerified(cn);
    }

    // 8. AtlasLib WeightedOutputs.removeEntry: use it.remove() instead of entries.remove(entry)
    static byte[] patchWeightedOutputs(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "removeEntry", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("remove")) {
                AbstractInsnNode p1 = prevReal(n); // aload 4 (entry)
                AbstractInsnNode p2 = prevReal(p1); // getfield entries
                AbstractInsnNode p3 = prevReal(p2); // aload 0
                AbstractInsnNode pop = nextReal(n); // pop
                if (p1 != null && p2 instanceof FieldInsnNode && p3 instanceof VarInsnNode && pop != null && pop.getOpcode() == Opcodes.POP) {
                    m.instructions.insertBefore(p3, new VarInsnNode(Opcodes.ALOAD, 3));
                    m.instructions.insertBefore(p3, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
                    m.instructions.remove(p3);
                    m.instructions.remove(p2);
                    m.instructions.remove(p1);
                    m.instructions.remove(n);
                    m.instructions.remove(pop);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("entries.remove not found in WeightedOutputs.removeEntry");
        mark(cn); return emitVerified(cn);
    }

    // 9. AtlasLib FixedOutputs.getResult(List, int): guard empty + modulo
    static byte[] patchFixedOutputs(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "getResult", "(Ljava/util/List;I)V");
        m.instructions.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entries", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entries", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entries", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEmpty);
        il.add(fNew(new Object[]{cn.name, "java/util/List", Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mark(cn); return emitVerified(cn);
    }

    // 10. AtlasLib RenderingUtils.renderPlanarQuad: signed ISHR -> unsigned IUSHR for alpha
    static byte[] patchRenderingUtils(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "renderPlanarQuad", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ISHR && isIntConst(prevReal(n), 24)) {
                m.instructions.set(n, new InsnNode(Opcodes.IUSHR));
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException(">> 24 not found in RenderingUtils.renderPlanarQuad");
        mark(cn); return emitVerified(cn);
    }

    // 11. AtlasLib PlanarQuadRenderer.getOffsetFor: store vector.add(...) back to vector (var 1)
    static byte[] patchPlanarQuadRenderer(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "getOffsetFor", "(Lnet/minecraft/core/Direction;Lnet/minecraft/world/phys/Vec3;I)Lnet/minecraft/world/phys/Vec3;");
        int hit = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/Vec3") && mi.name.equals("add")) {
                AbstractInsnNode pop = nextReal(n);
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    m.instructions.set(pop, new VarInsnNode(Opcodes.ASTORE, 1));
                    hit++;
                }
            }
        }
        if (hit != 6) throw new IllegalStateException("Expected 6 Vec3.add POPs in PlanarQuadRenderer.getOffsetFor, got " + hit);
        mark(cn); return emitVerified(cn);
    }

    // 12. AtlasLib TextUtils.toProperCase: guard isEmpty() and n + 1 < chars.length
    static byte[] patchTextUtils(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "toProperCase", "(Ljava/lang/String;)Ljava/lang/String;");
        m.instructions.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lNonEmpty = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        il.add(lDone);
        il.add(fNew(new Object[]{"java/lang/String"}, new Object[]{}));
        il.add(new LdcInsnNode(""));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNonEmpty);
        il.add(fNew(new Object[]{"java/lang/String"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '_'));
        il.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", "(CC)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toCharArray", "()[C", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.CALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Character", "toUpperCase", "(C)C", false));
        il.add(new InsnNode(Opcodes.CASTORE));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        LabelNode lEnd = new LabelNode();
        il.add(lLoop);
        il.add(fNew(new Object[]{"java/lang/String", "[C", Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.CALOAD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.CALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Character", "toUpperCase", "(C)C", false));
        il.add(new InsnNode(Opcodes.CASTORE));
        il.add(lNext);
        il.add(fNew(new Object[]{"java/lang/String", "[C", Opcodes.INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(fNew(new Object[]{"java/lang/String", "[C", Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "([C)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mark(cn); return emitVerified(cn);
    }

    // 13. AtlasLib PropertyString.getValue: check allowedValues.contains(value)
    static byte[] patchPropertyString(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "getValue", "(Ljava/lang/String;)Ljava/util/Optional;");
        m.instructions.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lMissing = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "allowedValues", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMissing));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMissing);
        il.add(fNew(new Object[]{cn.name, "java/lang/String"}, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mark(cn); return emitVerified(cn);
    }

    // 14. Architectury FluidStackTemplate.of(FluidStackTemplate): pass stack.value instead of stack
    static byte[] patchFluidStackTemplate(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "of", "(Ldev/architectury/fluid/FluidStackTemplate;)Ljava/lang/Object;");
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                m.instructions.insert(vi, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "Ljava/lang/Object;"));
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException("ALOAD 0 not found in FluidStackTemplate.of");
        mark(cn); return emitVerified(cn);
    }

    // 15. Architectury FluidStackImpl bridge getComponents(Object): call FluidStack.getComponents() without CHECKCAST
    static byte[] patchFluidStackImpl(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "getComponents", "(Ljava/lang/Object;)Lnet/minecraft/core/component/DataComponentMap;");
        m.instructions.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/fluids/FluidStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack",
            "getComponents", "()Lnet/minecraft/core/component/DataComponentMap;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mark(cn); return emitVerified(cn);
    }

    // 16. Architectury EventFactoryImpl.lambda$attachToForgeEventActor$0: remove ICancellableEvent check
    static byte[] patchEventFactoryImpl(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "lambda$attachToForgeEventActor$0", "(Ljava/lang/Object;)Ldev/architectury/event/EventResult;");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && ti.desc.equals("net/neoforged/bus/api/ICancellableEvent")) {
                start = prevReal(n); // ALOAD 0
                for (AbstractInsnNode k = n; k != null; k = k.getNext()) {
                    if (k.getOpcode() == Opcodes.ATHROW) { end = k; break; }
                }
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("ICancellableEvent guard not found");
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            if (!(cur instanceof LabelNode)) {
                m.instructions.remove(cur);
            }
            if (cur == end) break;
            cur = nx;
        }
        // Remove duplicate adjacent FrameNode if bci 27 and bci 54 frames now sit back-to-back.
        FrameNode prevFrame = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FrameNode fn) {
                if (prevFrame != null) m.instructions.remove(prevFrame);
                prevFrame = fn;
            } else if (!(n instanceof LabelNode) && !(n instanceof LineNumberNode)) {
                prevFrame = null;
            }
            n = nx;
        }
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 17. Architectury EventHandlerImplCommon: invert setSpawnCancelled + FarmlandTrample isFalse
    static byte[] patchEventHandlerImplCommon(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode sp = findMethod(cn, "eventLivingSpawnEvent", null);
        boolean spHit = false;
        for (AbstractInsnNode n = sp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setSpawnCancelled")) {
                LabelNode lTrue = new LabelNode(), lDone = new LabelNode();
                InsnList neg = new InsnList();
                neg.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
                neg.add(new InsnNode(Opcodes.ICONST_0));
                neg.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                neg.add(lTrue);
                neg.add(fNew(new Object[]{"net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent",
                    "dev/architectury/event/EventResult"}, new Object[]{"net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent"}));
                neg.add(new InsnNode(Opcodes.ICONST_1));
                neg.add(lDone);
                neg.add(fNew(new Object[]{"net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent",
                    "dev/architectury/event/EventResult"}, new Object[]{"net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent", Opcodes.INTEGER}));
                sp.instructions.insertBefore(n, neg);
                spHit = true;
                break;
            }
        }
        MethodNode ft = findMethod(cn, "event", "(Lnet/neoforged/neoforge/event/level/BlockEvent$FarmlandTrampleEvent;)V");
        boolean ftHit = false;
        for (AbstractInsnNode n = ft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("interruptsFurtherEvaluation")) {
                mi.name = "isFalse";
                ftHit = true;
                break;
            }
        }
        if (!spHit || !ftHit) throw new IllegalStateException("Expected spHit & ftHit, got " + spHit + "/" + ftHit);
        sp.localVariables = null;
        ft.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 18. Architectury EventFactory$EventImpl: sync isRegistered + single-read invoker()
    static byte[] patchEventImpl(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode ir = findMethod(cn, "isRegistered", "(Ljava/lang/Object;)Z");
        ir.access |= Opcodes.ACC_SYNCHRONIZED;

        String helperName = "oalgo$getOrUpdate";
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
            helperName, "()Ljava/lang/Object;", null, null);
        InsnList hl = helper.instructions;
        LabelNode lRet = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "invoker", "Ljava/lang/Object;"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "update", "()V", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "invoker", "Ljava/lang/Object;"));
        hl.add(lRet);
        hl.add(fNew(new Object[]{cn.name}, new Object[]{"java/lang/Object"}));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        MethodNode inv = findMethod(cn, "invoker", "()Ljava/lang/Object;");
        inv.instructions.clear();
        inv.localVariables = null;
        InsnList il = inv.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "invoker", "Ljava/lang/Object;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, helperName, "()Ljava/lang/Object;", false));
        il.add(lOk);
        il.add(fNew(new Object[]{cn.name}, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.ARETURN));
        mark(cn); return emitVerified(cn);
    }

    // 19. Architectury SplitPacketTransformer.inbound: add missing break after both case-2 error branches
    static byte[] patchSplitPacket(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "inbound", null);
        // Find the `TableSwitchInsnNode` / `LookupSwitchInsnNode` to locate case 2 and case 3 end break target.
        LabelNode breakTarget = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TableSwitchInsnNode ts) {
                breakTarget = ts.dflt;
                break;
            }
        }
        if (breakTarget == null) throw new IllegalStateException("TableSwitchInsnNode not found in inbound");
        // Insert GOTO breakTarget right after warning/release in both END error blocks:
        // Block A: "Received END packet for SplitPacketTransformer with no START packet" -> buf.release()
        // Block B: "Received mismatched END packet for SplitPacketTransformer" -> cache.remove(key)
        int added = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && idy.bsmArgs.length > 0
                && idy.bsmArgs[0] instanceof String s && s.contains("END packet")) {
                if (s.contains("id in cache is")) {
                    for (AbstractInsnNode k = n.getNext(); k != null; k = k.getNext()) {
                        if (k instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("remove")) {
                            AbstractInsnNode nx = nextReal(k);
                            if (nx != null && nx.getOpcode() == Opcodes.POP) {
                                AbstractInsnNode jmp = nextReal(nx);
                                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                                    ji.label = breakTarget;
                                } else {
                                    m.instructions.insert(nx, new JumpInsnNode(Opcodes.GOTO, breakTarget));
                                }
                                added++;
                                break;
                            }
                        }
                    }
                } else if (!s.contains("parts expected")) {
                    for (AbstractInsnNode k = n.getNext(); k != null; k = k.getNext()) {
                        if (k instanceof MethodInsnNode mi && mi.name.equals("release")) {
                            AbstractInsnNode nx = nextReal(k);
                            if (nx != null && nx.getOpcode() == Opcodes.POP) {
                                AbstractInsnNode jmp = nextReal(nx);
                                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                                    ji.label = breakTarget;
                                } else {
                                    m.instructions.insert(nx, new JumpInsnNode(Opcodes.GOTO, breakTarget));
                                }
                                added++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (added != 2) throw new IllegalStateException("Expected 2 missing breaks in SplitPacketTransformer.inbound, got " + added);
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 20-21. Potentials BaseEnergyStorage & ItemEnergyStorage: guard if (amount <= 0) return 0;
    static byte[] patchEnergyStorage(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        String[] targets = {"insert", "extract", "insertWithoutLimits", "extractWithoutLimits"};
        int count = 0;
        for (String name : targets) {
            for (MethodNode m : cn.methods) {
                if (m.name.equals(name) && m.desc.equals("(IZ)I")) {
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    g.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                    g.add(new InsnNode(Opcodes.ICONST_0));
                    g.add(new InsnNode(Opcodes.IRETURN));
                    g.add(lOk);
                    g.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                    m.instructions.insertBefore(m.instructions.getFirst(), g);
                    m.localVariables = null;
                    count++;
                }
            }
        }
        if (count != 4) throw new IllegalStateException("Expected 4 methods in " + cn.name + ", got " + count);
        mark(cn); return emitVerified(cn);
    }

    // 22-23. Potentials BaseFluidStorage & ItemFluidStorage: guard null/empty/<=0L in fill/drain
    static byte[] patchFluidStorage(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        String fs = "dev/architectury/fluid/FluidStack";
        int count = 0;
        for (MethodNode m : cn.methods) {
            boolean isFill = (m.name.equals("fill") || m.name.equals("fillWithoutLimits"))
                && m.desc.equals("(L" + fs + ";Z)J");
            boolean isDrain = (m.name.equals("drain") || m.name.equals("drainWithoutLimits"))
                && m.desc.equals("(L" + fs + ";Z)L" + fs + ";");
            if (!isFill && !isDrain) continue;
            LabelNode lRet = new LabelNode(), lOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fs, "isEmpty", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fs, "getAmount", "()J", false));
            g.add(new InsnNode(Opcodes.LCONST_0));
            g.add(new InsnNode(Opcodes.LCMP));
            g.add(new JumpInsnNode(Opcodes.IFGT, lOk));
            g.add(lRet);
            g.add(fNew(new Object[]{cn.name, fs, Opcodes.INTEGER}, new Object[]{}));
            if (isFill) {
                g.add(new InsnNode(Opcodes.LCONST_0));
                g.add(new InsnNode(Opcodes.LRETURN));
            } else {
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fs, "empty", "()L" + fs + ";", false));
                g.add(new InsnNode(Opcodes.ARETURN));
            }
            g.add(lOk);
            g.add(fNew(new Object[]{cn.name, fs, Opcodes.INTEGER}, new Object[]{}));
            m.instructions.insertBefore(m.instructions.getFirst(), g);
            m.localVariables = null;
            count++;
        }
        if (count < 2) throw new IllegalStateException("Expected >=2 fluid methods in " + cn.name + ", got " + count);
        mark(cn); return emitVerified(cn);
    }

    // 24. Potentials FluidAmountMapDataComponent: copy fluids/amounts before mutating
    static byte[] patchFluidAmountMap(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode sf = findMethod(cn, "setFluid", "(ILnet/minecraft/world/level/material/Fluid;)L" + cn.name + ";");
        sf.instructions.clear(); sf.localVariables = null;
        InsnList sl = sf.instructions;
        sl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluids", "Ljava/util/List;"));
        sl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", true));
        sl.add(new InsnNode(Opcodes.POP));
        sl.add(new TypeInsnNode(Opcodes.NEW, cn.name));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "amounts", "Ljava/util/List;"));
        sl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(Ljava/util/List;Ljava/util/List;)V", false));
        sl.add(new InsnNode(Opcodes.ARETURN));

        MethodNode sa = findMethod(cn, "setAmount", "(ILjava/lang/Long;)L" + cn.name + ";");
        sa.instructions.clear(); sa.localVariables = null;
        InsnList al = sa.instructions;
        al.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        al.add(new InsnNode(Opcodes.DUP));
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "amounts", "Ljava/util/List;"));
        al.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        al.add(new VarInsnNode(Opcodes.ASTORE, 3));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new VarInsnNode(Opcodes.ILOAD, 1));
        al.add(new VarInsnNode(Opcodes.ALOAD, 2));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", true));
        al.add(new InsnNode(Opcodes.POP));
        al.add(new TypeInsnNode(Opcodes.NEW, cn.name));
        al.add(new InsnNode(Opcodes.DUP));
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluids", "Ljava/util/List;"));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(Ljava/util/List;Ljava/util/List;)V", false));
        al.add(new InsnNode(Opcodes.ARETURN));
        mark(cn); return emitVerified(cn);
    }

    // 25. Cloth DynamicEntryListWidget.mouseScrolled: guard getItemCount() == 0
    static byte[] patchDynEntryList(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "mouseScrolled", "(DDDD)Z");
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getItemCount")) {
                AbstractInsnNode div = nextReal(n);
                if (div != null && div.getOpcode() == Opcodes.IDIV) {
                    LabelNode lNonZero = new LabelNode(), lDone = new LabelNode();
                    InsnList fix = new InsnList();
                    fix.add(new InsnNode(Opcodes.DUP));
                    fix.add(new JumpInsnNode(Opcodes.IFNE, lNonZero));
                    fix.add(new InsnNode(Opcodes.POP));
                    fix.add(new InsnNode(Opcodes.POP));
                    fix.add(new InsnNode(Opcodes.ICONST_0));
                    fix.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                    fix.add(lNonZero);
                    fix.add(fNew(new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/Iterator"},
                        new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}));
                    fix.add(new InsnNode(Opcodes.IDIV));
                    fix.add(lDone);
                    fix.add(fNew(new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/Iterator"},
                        new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}));
                    m.instructions.insert(n, fix);
                    m.instructions.remove(div);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("getItemCount() IDIV not found in DynamicEntryListWidget.mouseScrolled");
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 26. Cloth Dynamic*SmoothScrollingEntryListWidget.mouseScrolled: Math.clamp(this.scroll, 0, max) instead of amountY
    static byte[] patchSmoothScrolling(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "mouseScrolled", "(DDDD)Z");
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("clamp")) {
                AbstractInsnNode cur = n.getPrevious();
                for (int k = 0; k < 12 && cur != null; k++, cur = cur.getPrevious()) {
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD && vi.var == 7) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scroll", "D"));
                        m.instructions.insertBefore(vi, rep);
                        m.instructions.remove(vi);
                        hit = true;
                        break;
                    }
                }
                break;
            }
        }
        if (!hit) throw new IllegalStateException("Math.clamp(amountY, ...) not found in " + cn.name);
        mark(cn); return emitVerified(cn);
    }

    // 27. Cloth GlobalizedClothConfigScreen: mask textColor & 0x00FFFFFF before ORing alpha << 24 (2 sites)
    static byte[] patchGlobalizedScreen(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "extractRenderState", null);
        int hit = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IOR) {
                AbstractInsnNode prev = prevReal(n);
                if (prev != null && prev.getOpcode() == Opcodes.ISHL) {
                    // Find preceding ILOAD (textColor) before the clamp expression
                    AbstractInsnNode scan = prev;
                    for (int k = 0; k < 28 && scan != null; k++, scan = scan.getPrevious()) {
                        if (scan instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD) {
                            // Check if this is right before pushing 1.0/this.sideSlider...
                            AbstractInsnNode after = nextReal(vi);
                            if (after != null && (after.getOpcode() == Opcodes.DCONST_1 || after.getOpcode() == Opcodes.ALOAD)) {
                                InsnList mask = new InsnList();
                                mask.add(new LdcInsnNode(Integer.valueOf(0x00FFFFFF)));
                                mask.add(new InsnNode(Opcodes.IAND));
                                m.instructions.insert(vi, mask);
                                hit++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (hit != 2) throw new IllegalStateException("Expected 2 masked arrow colors, got " + hit);
        mark(cn); return emitVerified(cn);
    }

    // 28. Cloth DropdownMenuBuilder$TopCellElementBuilder: catch IdentifierException instead of NumberFormatException
    static byte[] patchDropdownId(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        int hit = 0;
        for (MethodNode m : cn.methods) {
            if (m.tryCatchBlocks == null) continue;
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if ("java/lang/NumberFormatException".equals(tcb.type)) {
                    tcb.type = "net/minecraft/IdentifierException";
                    hit++;
                }
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.stack != null) {
                    for (int i = 0; i < fn.stack.size(); i++) {
                        if ("java/lang/NumberFormatException".equals(fn.stack.get(i))) {
                            fn.stack.set(i, "net/minecraft/IdentifierException");
                        }
                    }
                }
            }
        }
        if (hit == 0) throw new IllegalStateException("NumberFormatException catch not found in TopCellElementBuilder");
        mark(cn); return emitVerified(cn);
    }

    // 29. me.shedaniel.math.Rectangle.contains(int,int,int,int): contains(x+w, y+h)
    static byte[] patchRectangle(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "contains", "(IIII)Z");
        m.instructions.clear(); m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "contains", "(II)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "contains", "(II)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mark(cn); return emitVerified(cn);
    }

    // 30. YACL3 SimpleStateManager.set: save old pendingValue before overwrite
    static byte[] patchSimpleStateManager(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "set", "(Ljava/lang/Object;)V");
        // Capture oldValue in local 3 at head, replace second GETFIELD pendingValue (after PUTFIELD) with ALOAD 3
        InsnList save = new InsnList();
        save.add(new VarInsnNode(Opcodes.ALOAD, 0));
        save.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pendingValue", "Ljava/lang/Object;"));
        save.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.insertBefore(m.instructions.getFirst(), save);
        boolean putSeen = false, fixed = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("pendingValue")) {
                putSeen = true;
            } else if (putSeen && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("pendingValue")) {
                AbstractInsnNode al0 = prevReal(fi);
                m.instructions.set(fi, new VarInsnNode(Opcodes.ALOAD, 3));
                if (al0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    m.instructions.remove(al0);
                }
                fixed = true;
                break;
            }
        }
        if (!fixed) throw new IllegalStateException("pendingValue read after put not found in SimpleStateManager.set");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null) {
                List<Object> nl = new ArrayList<>(fn.local);
                while (nl.size() < 3) nl.add(Opcodes.TOP);
                if (nl.size() == 3) nl.add("java/lang/Object");
                else nl.set(3, "java/lang/Object");
                fn.local = nl;
            }
        }
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 31. YACL3 EnumCyclerImpl.lambda$createController$0: noneMatch -> anyMatch
    static byte[] patchEnumCyclerImpl(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "lambda$createController$0", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/IntStream") && mi.name.equals("noneMatch")) {
                mi.name = "anyMatch";
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException("IntStream.noneMatch not found in EnumCyclerImpl");
        mark(cn); return emitVerified(cn);
    }

    // 32. YACL3 EnumDropdownController.isValueValid: compare lowercase constant (Locale.ROOT)
    static byte[] patchEnumDropdownController(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "isValueValid", "(Ljava/lang/String;)Z");
        int lowerFix = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("equals")) {
                m.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
                m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
                // Wait: stack before equals is (constant, value); toLowerCase on top lowers value, not constant!
                // Replace equals with equalsIgnoreCase!
                throw new IllegalStateException("unreachable");
            }
        }
        throw new IllegalStateException("unreachable");
    }

    static byte[] patchEnumDropdownClean(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "isValueValid", "(Ljava/lang/String;)Z");
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String")
                && mi.name.equals("equals") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                mi.name = "equalsIgnoreCase";
                mi.desc = "(Ljava/lang/String;)Z";
                hit = true;
                break;
            }
        }
        if (!hit) throw new IllegalStateException("String.equals not found in EnumDropdownController.isValueValid");
        mark(cn); return emitVerified(cn);
    }

    // 33. Platform BiomePlacement$Event.addBiome: remove double Climate.quantizeCoord(offset)
    static byte[] patchBiomePlacementEvent(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "addBiome", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("quantizeCoord")) {
                AbstractInsnNode l2f = nextReal(n);
                if (l2f != null && l2f.getOpcode() == Opcodes.L2F) {
                    m.instructions.remove(n);
                    m.instructions.remove(l2f);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("quantizeCoord; L2F not found in BiomePlacement$Event.addBiome");
        markInterface(cn); return emitVerified(cn);
    }

    // 34. Platform FogRendering.lambda$static$1: chain all listeners instead of returning on arr$[0]
    static byte[] patchFogRendering(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "lambda$static$1", null);
        AbstractInsnNode loopHead = null;
        AbstractInsnNode freturnInLoop = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5 && loopHead == null) {
                loopHead = n.getPrevious() instanceof LabelNode ln ? ln : null;
                if (loopHead == null) {
                    loopHead = new LabelNode();
                    m.instructions.insertBefore(n, loopHead);
                }
            }
            if (loopHead != null && n.getOpcode() == Opcodes.FRETURN && freturnInLoop == null) {
                freturnInLoop = n;
                break;
            }
        }
        if (loopHead == null || freturnInLoop == null) throw new IllegalStateException("Loop not found in FogRendering.lambda$static$1");
        InsnList cont = new InsnList();
        cont.add(new VarInsnNode(Opcodes.FSTORE, 2));
        cont.add(new IincInsnNode(5, 1));
        cont.add(new JumpInsnNode(Opcodes.GOTO, (LabelNode) loopHead));
        m.instructions.insertBefore(freturnInLoop, cont);
        m.instructions.remove(freturnInLoop);
        m.localVariables = null;
        markInterface(cn); return emitVerified(cn);
    }

    // 35. ForgeEndertech TileSharedDataMsg & Wind$WindMsg: reject server-side receipt (S2C only)
    static byte[] patchS2COnlyMsg(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "handle", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;)V");
        LabelNode lClient = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lClient)); // fallback handled below
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        g.add(new InsnNode(Opcodes.RETURN));
        // Fix null check: if (level == null || !level.isClientSide()) return;
        LabelNode lNonNull = new LabelNode(), lRet = new LabelNode();
        InsnList g2 = new InsnList();
        g2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g2.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        g2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        g2.add(new JumpInsnNode(Opcodes.IFNE, lNonNull));
        g2.add(lRet);
        g2.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/entity/player/Player"}, new Object[]{}));
        g2.add(new InsnNode(Opcodes.RETURN));
        g2.add(lNonNull);
        g2.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/entity/player/Player"}, new Object[]{}));
        m.instructions.insertBefore(m.instructions.getFirst(), g2);
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 36. ForgeEndertech EnergyStorage.insert/extract: call updateSnapshots(transaction) BEFORE mutating energy
    static byte[] patchEnderEnergyStorage(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        int fixed = 0;
        for (String name : new String[]{"insert", "extract"}) {
            MethodNode m = findMethod(cn, name, "(ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I");
            AbstractInsnNode putEnergy = null, updCall = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("energy")) {
                    putEnergy = fi;
                }
                if (putEnergy != null && n instanceof MethodInsnNode mi && mi.name.equals("updateSnapshots")) {
                    updCall = mi;
                    break;
                }
            }
            if (putEnergy == null || updCall == null) throw new IllegalStateException("energy/updateSnapshots not found in " + name);
            // Move `ALOAD 0; GETFIELD energyJournal; ALOAD 2; INVOKEVIRTUAL updateSnapshots` before `ALOAD 0; DUP; GETFIELD energy...`
            AbstractInsnNode snapStart = prevReal(prevReal(prevReal(updCall)));
            AbstractInsnNode putStart = prevReal(prevReal(prevReal(prevReal(prevReal(putEnergy)))));
            List<AbstractInsnNode> nodes = new ArrayList<>();
            for (AbstractInsnNode c = snapStart; c != null; c = c.getNext()) {
                nodes.add(c);
                if (c == updCall) break;
            }
            InsnList moved = new InsnList();
            for (AbstractInsnNode c : nodes) {
                m.instructions.remove(c);
                if (!(c instanceof LineNumberNode)) moved.add(c);
            }
            m.instructions.insertBefore(putStart, moved);
            m.localVariables = null;
            fixed++;
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 fixes in EnergyStorage");
        mark(cn); return emitVerified(cn);
    }

    // 37. ForgeEndertech AbstractGroupMap.put: store newly created inner map in this.map
    static byte[] patchAbstractGroupMap(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;");
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/ConcurrentHashMap") && mi.name.equals("<init>")) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    InsnList putMap = new InsnList();
                    putMap.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    putMap.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "map", "Ljava/util/Map;"));
                    putMap.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    putMap.add(new VarInsnNode(Opcodes.ALOAD, vi.var));
                    putMap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                        "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                    putMap.add(new InsnNode(Opcodes.POP));
                    m.instructions.insert(st, putMap);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("ConcurrentHashMap init not found in AbstractGroupMap.put");
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    // 38. ForgeEndertech IPole.breakDown: y <= top.getY() - quantity instead of y < top.getY()
    static byte[] patchIPole(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "breakDown", null);
        boolean hit = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getY")) {
                AbstractInsnNode cmp = nextReal(n);
                if (cmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                    // Replace `y >= top.getY()` with `y > top.getY() - quantity` (ILOAD 3 = quantity)
                    m.instructions.insert(n, new InsnNode(Opcodes.ISUB));
                    m.instructions.insert(n, new VarInsnNode(Opcodes.ILOAD, 3));
                    ji.setOpcode(Opcodes.IF_ICMPGT);
                    hit = true;
                    break;
                }
            }
        }
        if (!hit) throw new IllegalStateException("y < top.getY() loop not found in IPole.breakDown");
        m.localVariables = null;
        markInterface(cn); return emitVerified(cn);
    }

    // 39. BaguetteLib DelaunayTriangulator.triangulate: Math.abs on vector.x and vector.y
    static byte[] patchDelaunay(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "triangulate", "()V");
        int hit = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                && fi.owner.endsWith("Vector2D") && (fi.name.equals("x") || fi.name.equals("y"))) {
                m.instructions.insert(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
                hit++;
            }
        }
        if (hit != 2) throw new IllegalStateException("Expected 2 Vector2D x/y abs fixes, got " + hit);
        mark(cn); return emitVerified(cn);
    }

    // 40. BaguetteLib PlayerEquipmentMixin: retarget setItemSlot to 3-arg overload
    static byte[] patchPlayerEquipMixin(byte[] in, boolean chk) {
        ClassNode cn = new ClassNode(); new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null; if (chk) return new byte[0];
        MethodNode m = findMethod(cn, "onSetItemSlot", null);
        m.desc = "(Lnet/minecraft/world/entity/EquipmentSlot;Lnet/minecraft/world/item/ItemStack;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        boolean hit = false;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("method".equals(an.values.get(i))) {
                            an.values.set(i + 1, List.of(
                                "setItemSlot(Lnet/minecraft/world/entity/EquipmentSlot;Lnet/minecraft/world/item/ItemStack;Z)V"));
                            hit = true;
                        }
                    }
                }
            }
        }
        if (!hit) throw new IllegalStateException("@Inject method not found on PlayerEquipmentMixin.onSetItemSlot");
        // Shift CallbackInfo local index from 3 -> 4 (boolean silent now occupies slot 3)
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var >= 3) vi.var++;
            else if (n instanceof IincInsnNode ii && ii.var >= 3) ii.var++;
            else if (n instanceof FrameNode fn && fn.local != null && fn.local.size() >= 4) {
                List<Object> nl = new ArrayList<>(fn.local);
                nl.add(3, Opcodes.INTEGER);
                fn.local = nl;
            }
        }
        m.localVariables = null;
        mark(cn); return emitVerified(cn);
    }

    static byte[] dispatch(String rel, byte[] in, boolean chk) {
        return switch (rel) {
            case "net/smileycorp/atlas/api/metals/MetalRegistry.class" -> patchMetalRegistry(in, chk);
            case "net/smileycorp/atlas/api/util/VecMath.class" -> patchVecMath(in, chk);
            case "net/smileycorp/atlas/api/data/BinaryOperation.class",
                 "net/smileycorp/atlas/api/data/ComparableOperation.class",
                 "net/smileycorp/atlas/api/data/UnaryOperation.class" -> patchOperationRegister(in, chk);
            case "net/smileycorp/atlas/api/util/RecipeUtils.class" -> patchRecipeUtilsClean(in, chk);
            case "net/smileycorp/atlas/api/data/NBTExplorer.class" -> patchNBTExplorer(in, chk);
            case "net/smileycorp/atlas/api/util/WeightedOutputs.class" -> patchWeightedOutputs(in, chk);
            case "net/smileycorp/atlas/api/util/FixedOutputs.class" -> patchFixedOutputs(in, chk);
            case "net/smileycorp/atlas/api/client/RenderingUtils.class" -> patchRenderingUtils(in, chk);
            case "net/smileycorp/atlas/api/client/PlanarQuadRenderer.class" -> patchPlanarQuadRenderer(in, chk);
            case "net/smileycorp/atlas/api/util/TextUtils.class" -> patchTextUtils(in, chk);
            case "net/smileycorp/atlas/api/block/PropertyString.class" -> patchPropertyString(in, chk);
            case "dev/architectury/fluid/FluidStackTemplate.class" -> patchFluidStackTemplate(in, chk);
            case "dev/architectury/fluid/neoforge/FluidStackImpl.class" -> patchFluidStackImpl(in, chk);
            case "dev/architectury/event/neoforge/EventFactoryImpl.class" -> patchEventFactoryImpl(in, chk);
            case "dev/architectury/event/neoforge/EventHandlerImplCommon.class" -> patchEventHandlerImplCommon(in, chk);
            case "dev/architectury/event/EventFactory$EventImpl.class" -> patchEventImpl(in, chk);
            case "dev/architectury/networking/transformers/SplitPacketTransformer.class" -> patchSplitPacket(in, chk);
            case "com/fej1fun/potentials/energy/BaseEnergyStorage.class",
                 "com/fej1fun/potentials/energy/ItemEnergyStorage.class" -> patchEnergyStorage(in, chk);
            case "com/fej1fun/potentials/fluid/BaseFluidStorage.class",
                 "com/fej1fun/potentials/fluid/ItemFluidStorage.class" -> patchFluidStorage(in, chk);
            case "com/fej1fun/potentials/components/FluidAmountMapDataComponent.class" -> patchFluidAmountMap(in, chk);
            case "me/shedaniel/clothconfig2/gui/widget/DynamicEntryListWidget.class" -> patchDynEntryList(in, chk);
            case "me/shedaniel/clothconfig2/gui/widget/DynamicSmoothScrollingEntryListWidget.class",
                 "me/shedaniel/clothconfig2/gui/widget/DynamicNewSmoothScrollingEntryListWidget.class" -> patchSmoothScrolling(in, chk);
            case "me/shedaniel/clothconfig2/gui/GlobalizedClothConfigScreen.class" -> patchGlobalizedScreen(in, chk);
            case "me/shedaniel/clothconfig2/impl/builders/DropdownMenuBuilder$TopCellElementBuilder.class" -> patchDropdownId(in, chk);
            case "me/shedaniel/math/Rectangle.class" -> patchRectangle(in, chk);
            case "dev/isxander/yacl3/impl/SimpleStateManager.class" -> patchSimpleStateManager(in, chk);
            case "dev/isxander/yacl3/config/v2/impl/autogen/EnumCyclerImpl.class" -> patchEnumCyclerImpl(in, chk);
            case "dev/isxander/yacl3/gui/controllers/dropdown/EnumDropdownController.class" -> patchEnumDropdownClean(in, chk);
            case "com/blackgear/platform/common/worldgen/placement/BiomePlacement$Event.class" -> patchBiomePlacementEvent(in, chk);
            case "com/blackgear/platform/client/event/FogRendering.class" -> patchFogRendering(in, chk);
            case "com/endertech/minecraft/forge/network/TileSharedDataMsg.class",
                 "com/endertech/minecraft/forge/world/Wind$WindMsg.class" -> patchS2COnlyMsg(in, chk);
            case "com/endertech/minecraft/forge/data/EnergyStorage.class" -> patchEnderEnergyStorage(in, chk);
            case "com/endertech/minecraft/forge/data/AbstractGroupMap.class" -> patchAbstractGroupMap(in, chk);
            case "com/endertech/minecraft/forge/blocks/IPole.class" -> patchIPole(in, chk);
            case "com/leclowndu93150/baguettelib/math/delaunay/DelaunayTriangulator.class" -> patchDelaunay(in, chk);
            case "com/leclowndu93150/baguettelib/mixin/PlayerEquipmentMixin.class" -> patchPlayerEquipMixin(in, chk);
            default -> throw new IllegalArgumentException("Unexpected class: " + rel);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean chk = "check".equals(mode);
        if (!chk && !"apply".equals(mode)) throw new IllegalArgumentException("mode apply|check");
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            byte[] in = Files.readAllBytes(inDir.resolve(rel));
            byte[] out = dispatch(rel, in, chk);
            if (out != null) {
                pending++;
                if (!chk) {
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("PENDING=" + pending);
        if (chk && pending > 0) System.exit(2);
    }
}
"""


def _run_asm(mode: str, jar_path: Path, asm_dir: Path | None = None) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s18_sl_") as tmp_s:
        tmp = Path(tmp_s)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        cls_dir = tmp / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()
        src = tmp / "PatchS18SharedLibs.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
        subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(src)], check=True)
        res = subprocess.run(
            [java, "-cp", f"{cls_dir};{asm_cp}", "PatchS18SharedLibs", mode, str(in_dir), str(out_dir), *TARGET_CLASSES],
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
    java = find_java_tool("java")
    javac = find_java_tool("javac")
    sep = ";" if sys.platform == "win32" else ":"
    override_cp = os.environ.get("OALGO_VERIFY_CP")
    game_cp = override_cp if override_cp else find_game_classpath()
    probe_src = r"""
public class VerifyS18Sl {
    public static void main(String[] args) throws Throwable {
        ClassLoader cl = VerifyS18Sl.class.getClassLoader();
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
    with tempfile.TemporaryDirectory(prefix="s18_sl_ver_") as tmp_s:
        tmp = Path(tmp_s)
        src = tmp / "VerifyS18Sl.java"
        src.write_text(probe_src, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(src)], check=True)
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        full_cp = f"{tmp}{sep}{jar_path}{sep}{game_cp}".replace("\\", "/")
        argfile = tmp / "cp.arg"
        argfile.write_text(f"-cp\n\"{full_cp}\"\n", encoding="utf-8")
        res = subprocess.run(
            [java, "-Xverify:all", f"@{argfile}", "VerifyS18Sl", *cls_names],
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
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nj:
                    if nj.testzip() is not None:
                        bad_jij.append(n)
        return dups, bad_jij


def apply_jar(jar_path: Path, asm_dir: Path | None = None) -> int:
    _, reps = _run_asm("apply", jar_path, asm_dir)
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
    with tempfile.TemporaryDirectory(prefix="s18_sl_test_") as tmp_s:
        tmp = Path(tmp_s)
        j1 = tmp / "a.jar"
        j2 = tmp / "b.jar"
        j3 = tmp / "c.jar"
        shutil.copy2(jar_path, j1)
        apply_jar(j1, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(jar_path, j2)
        apply_jar(j2, asm_dir)
        det = sha256_file(j2) == h1
        shutil.copy2(j1, j3)
        apply_jar(j3, asm_dir)
        idem = sha256_file(j3) == h1 and check_jar(j1, asm_dir) == 0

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
