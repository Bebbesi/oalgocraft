#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON audit patcher for Titanium-Suite-26.4.jar (MC 26.4).

Target JAR:
  C:\\oalgocraft\\_build\\merged-suites-v4\\Titanium-Suite-26.4.jar
  (Contains titanium, industrialforegoing, functionalstorage; preserves ALL prior Oalgo patches.)

Fixes applied (OW2 ASM 9.x, ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW
frames, CheckClassAdapter, BasicVerifier, ZERO COMPUTE_FRAMES):

A. MC 26.4 SDL3 Mouse Button Fixes (1=Left, 2=Middle, 3=Right; NOT GLFW 0/1/2):
  1. `ArmoryCabinetScreen.mouseClicked`: `event.button() == 0` -> `1` (restores scrollbar drag).
  2. `BasicContainerScreen.{mouseClicked,mouseReleased}`: `event.button() == 0` -> `1`.
  3. `ScreenAddonScreen.{mouseClicked,mouseReleased}`: `event.button() == 0` -> `1`.
  4. `FacingHandlerScreenAddon.mouseClicked(DDI)Z`: `button == 1` -> `3` (stops swallowing LMB).
  5. `TankScreenAddon.lambda$mouseClicked$0`: `button == 0` -> `1` (fill), `button == 1` -> `3` (drain).
  6. `ItemInfinityBackpack.handleButtonMessage`: `button == 0` -> `1` (x2), `button == 1` -> `3` (x2).

B. P0 Correctness, Crash, Memory-Leak & Bad-Port Fixes:
  7. `OreLaserBaseTile`:
     - `processRecipe`: fixes bug using unfiltered `entities.getFirst()` instead of
       `(LivingEntity) filtered.getFirst()` (was damaging the wrong mob!); zero-stream loop.
     - `onWork`: zero-stream recipe loop caching `dimensionType`/`biome` outside loop.
     - `executeRecipe`: bounds-checks `ingredientStacks.length > 0` before `[0]`.
     - `ClientScreen.lambda$addDepthInput$1`: safe `parseIntOrNull` (no uncaught NumberFormatException).
  8. `FluidLaserBaseTile`:
     - `onWork`: bounds-checks `FluidUtils.ingredientStacks.length > 0`.
     - `ClientScreen.lambda$addDepthInput$1`: safe `parseIntOrNull` (no crash on "-" or non-digits).
  9. `CompactingUtil`:
     - `findLowerTier`: replaces `HashMap` with `IdentityHashMap`, adds missing `continue` on
       `IGNORE_CRAFTING_CHECK`, eliminates `display().stream()` & `getIngredients().stream()`.
     - `createContainerAndFill`: replaces `IntStream.range` with plain indexed loop.
 10. `ConveyorSplittingUpgrade`:
     - `update`: zero-alloc reverse loop removing `entity == null || entity.isRemoved() || !intersects`
       (fixes entityFilter / handlingEntities memory leak!).
     - `deserializeNBT`: defaults null `Direction.byName(...)` to `this.getSide()`.
 11. `TransporterItemType`:
     - `update`: clamps `extractSlot >= origin.size()` to `0` (prevents IOOBE on shrunk container).
     - `findSlot`: calls `ItemUtil.getStack(origin, i)` once per slot instead of 3x.
     - `handleRenderSync`: caps queue length at `QUEUE_SIZE` (6) to prevent unbounded growth.
 12. `TransporterFluidType`:
     - `handleRenderSync`: caps queue length at `QUEUE_SIZE` (6) to prevent unbounded growth.
 13. `MycelialReactorTile`:
     - Uses `Collections.synchronizedMap(new WeakHashMap<>())` (stops retaining unloaded Levels) and
       eliminates `new ArrayList<>()` on every `serverTick` and `LevelTickEvent.Post` when empty.
 14. `DissolutionChamberTile.checkForRecipe`:
     - Zero-stream indexed loop replacing `RecipeUtil.getRecipes(...).stream().filter().findFirst()`.

C. P0 Uncached Reflection, Dead Frame Loops & Hot-Path Allocs:
 15. `ItemControllableDrawerTile.preventInteraction`:
     - Caches `FTBChunksManager.preventInteraction` `Method` statically (no per-click `Class.forName`).
 16. `AlmostUnifiedAdapter$Adapter.getPreferredItemForTag`:
     - Caches `AlmostUnified.INSTANCE` + `getTagTargetItem` `Method` statically.
 17. `MobCrusherTile`:
     - Shares single `static final` `Method` for `Mob.dropCustomDeathLoot` (was reflected per BE).
     - Zero-stream `work()` picking first matching `Mob`.
 18. `SlaughterFactoryTile.work`:
     - Zero-stream loop picking first alive non-invulnerable `Mob`.
 19. `PlantGathererTile.work`:
     - Replaces `BlockUtils.getBlockPosInAABB(...).size()` with O(1) `aabbVolume(AABB)` math.
     - Replaces both `PLANT_RECOLLECTABLES_REGISTRY.stream()` lookups with zero-stream loops.
 20. `HydroponicBedTile.findRecollectable`:
     - Zero-stream loop over `PLANT_RECOLLECTABLES_REGISTRY`.
 21. `ExplosionTickHandler.serverTick`:
     - Fast-exits when lists are empty & reverse-indexed removal (eliminates 2 ArrayList copies/tick).
 22. `IFClientEvents.blockOverlayEvent`:
     - Removes dead per-frame loop allocating up to 169 VoxelShapes/Outlines for a no-op lambda.
 23. `ConnectedDrawers`:
     - Rejects `StorageControllerTile` (subclass of `ItemControllableDrawerTile`) in `rebuild()` loop 1
       so a controller can never trigger 20 Hz infinite rebuilds.
     - Zero-stream `rebuildShapes()`.
 24. `ChorusCache.<init>`:
     - Adds `world.isLoaded(pos)` guard + `HashSet<BlockPos>` visited set (fixes O(N^2) `contains`).
 25. `TreeCache.scanForTreeBlockSection`:
     - Adds `world.isLoaded(pos)` guard before `getBlockState` (prevents forest chunk force-loads).
 26. `BasicContainerScreen`:
     - Zero-stream `extractBackground` (2 addon passes) and `children()`.
 27. `BasicAddonContainer.update`:
     - Zero-stream indexed loop over `this.slots`.

D. Asset Fix:
 28. `assets/industrialforegoing/models/item/hydroponic_simulation_processor.json`:
     - Adds `"particle": "industrialforegoing:item/hydroponic_simulation_processor"` for MC 26.4
       `MaterialBaker` parity.

Usage:
  python -B port/tools/patch_swarm_v23_titanium_audit_26_4.py --check [jar]
  python -B port/tools/patch_swarm_v23_titanium_audit_26_4.py --apply [jar]
  python -B port/tools/patch_swarm_v23_titanium_audit_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Titanium-Suite-26.4.jar")
HELPER_ENTRY = "com/hrznstudio/titanium/OalgoTitaniumAuditHelper.class"
MODEL_ENTRY = "assets/industrialforegoing/models/item/hydroponic_simulation_processor.json"
MODEL_PARTICLE = "industrialforegoing:item/hydroponic_simulation_processor"

TARGET_CLASSES = [
    "com/buuz135/functionalstorage/client/gui/ArmoryCabinetScreen.class",
    "com/hrznstudio/titanium/client/screen/container/BasicContainerScreen.class",
    "com/hrznstudio/titanium/client/screen/ScreenAddonScreen.class",
    "com/hrznstudio/titanium/client/screen/addon/FacingHandlerScreenAddon.class",
    "com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class",
    "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class",
    "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile.class",
    "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile$ClientScreen.class",
    "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile.class",
    "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile$ClientScreen.class",
    "com/buuz135/functionalstorage/util/CompactingUtil.class",
    "com/buuz135/industrial/block/transportstorage/conveyor/ConveyorSplittingUpgrade.class",
    "com/buuz135/industrial/block/transportstorage/transporter/TransporterItemType.class",
    "com/buuz135/industrial/block/transportstorage/transporter/TransporterFluidType.class",
    "com/buuz135/industrial/block/generator/tile/MycelialReactorTile.class",
    "com/buuz135/industrial/block/core/tile/DissolutionChamberTile.class",
    "com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile.class",
    "com/hrznstudio/titanium/compat/almostunified/AlmostUnifiedAdapter$Adapter.class",
    "com/buuz135/industrial/block/agriculturehusbandry/tile/MobCrusherTile.class",
    "com/buuz135/industrial/block/agriculturehusbandry/tile/SlaughterFactoryTile.class",
    "com/buuz135/industrial/block/agriculturehusbandry/tile/PlantGathererTile.class",
    "com/buuz135/industrial/block/agriculturehusbandry/tile/HydroponicBedTile.class",
    "com/buuz135/industrial/utils/explosion/ExplosionTickHandler.class",
    "com/buuz135/industrial/proxy/client/event/IFClientEvents.class",
    "com/buuz135/functionalstorage/util/ConnectedDrawers.class",
    "com/buuz135/industrial/utils/apihandlers/plant/ChorusCache.class",
    "com/buuz135/industrial/utils/apihandlers/plant/TreeCache.class",
    "com/hrznstudio/titanium/container/BasicAddonContainer.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchTitaniumAudit {
    static final String HELPER = "com/hrznstudio/titanium/OalgoTitaniumAuditHelper";
    static final String OALGO_MARKER = "oalgo$titaniumAuditV1";

    static void fail(String msg) {
        System.err.println("PRECOND_FAIL: " + msg);
        System.exit(2);
    }

    static ClassNode readClass(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), ClassReader.EXPAND_FRAMES);

        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            try {
                analyzer.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                System.err.println("BASIC_VERIFIER_FAIL " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage());
                System.exit(3);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(OALGO_MARKER)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                OALGO_MARKER, "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && (desc == null || fn.desc.equals(desc))) return fn;
        }
        return null;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc, String sig) {
        if (findField(cn, name, desc) == null) {
            cn.fields.add(new FieldNode(access, name, desc, sig, null));
        }
    }

    static int countOpcode(MethodNode mn, int opcode) {
        int c = 0;
        for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == opcode) c++;
        return c;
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

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (val == 0 && n.getOpcode() == Opcodes.ICONST_0) return true;
        if (val == 1 && n.getOpcode() == Opcodes.ICONST_1) return true;
        if (val == 2 && n.getOpcode() == Opcodes.ICONST_2) return true;
        if (val == 3 && n.getOpcode() == Opcodes.ICONST_3) return true;
        return n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == val;
    }

    static InsnNode iconst(int val) {
        return switch (val) {
            case 0 -> new InsnNode(Opcodes.ICONST_0);
            case 1 -> new InsnNode(Opcodes.ICONST_1);
            case 2 -> new InsnNode(Opcodes.ICONST_2);
            case 3 -> new InsnNode(Opcodes.ICONST_3);
            default -> throw new IllegalArgumentException("bad iconst " + val);
        };
    }

    static void checkButtonCompare(MethodNode mn, int slotOrCallKind, String desc, int expectedOld, int newVal, int expectedHits) {
        // Replaces `event.button() == expectedOld` (IFNE/IFEQ) or `ILOAD button; ICONST_old; IF_ICMPNE/IF_ICMPEQ`
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (slotOrCallKind == -1 && n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent")
                    && mi.name.equals("button") && mi.desc.equals("()I")) {
                AbstractInsnNode nx = nextReal(n);
                if (expectedOld == 0 && nx != null && (nx.getOpcode() == Opcodes.IFNE || nx.getOpcode() == Opcodes.IFEQ)) {
                    InsnList ins = new InsnList();
                    ins.add(iconst(newVal));
                    mn.instructions.insert(n, ins);
                    JumpInsnNode j = (JumpInsnNode) nx;
                    j.setOpcode(j.getOpcode() == Opcodes.IFNE ? Opcodes.IF_ICMPNE : Opcodes.IF_ICMPEQ);
                    hits++;
                } else if (nx != null && isIntConst(nx, expectedOld)) {
                    AbstractInsnNode j = nextReal(nx);
                    if (j != null && (j.getOpcode() == Opcodes.IF_ICMPNE || j.getOpcode() == Opcodes.IF_ICMPEQ)) {
                        mn.instructions.set(nx, iconst(newVal));
                        hits++;
                    }
                }
            } else if (slotOrCallKind >= 0 && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == slotOrCallKind) {
                AbstractInsnNode nx = nextReal(n);
                if (expectedOld == 0 && nx != null && (nx.getOpcode() == Opcodes.IFNE || nx.getOpcode() == Opcodes.IFEQ)) {
                    InsnList ins = new InsnList();
                    ins.add(iconst(newVal));
                    mn.instructions.insert(n, ins);
                    JumpInsnNode j = (JumpInsnNode) nx;
                    j.setOpcode(j.getOpcode() == Opcodes.IFNE ? Opcodes.IF_ICMPNE : Opcodes.IF_ICMPEQ);
                    hits++;
                } else if (nx != null && isIntConst(nx, expectedOld)) {
                    AbstractInsnNode j = nextReal(nx);
                    if (j != null && (j.getOpcode() == Opcodes.IF_ICMPNE || j.getOpcode() == Opcodes.IF_ICMPEQ)) {
                        mn.instructions.set(nx, iconst(newVal));
                        hits++;
                    }
                }
            }
        }
        if (hits != expectedHits) {
            fail(desc + ": expected " + expectedHits + " button compare(s) for " + expectedOld + "->" + newVal + ", got " + hits);
        }
    }

    static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        // Static fields for reflection caches & MycelialReactorTile WeakHashMap
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "ftbChecked", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "ftbMethod", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "auChecked", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "auInstance", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "auMethod", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "dropLootChecked", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "dropLootMethod", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "MYCELIAL_POSITIONS", "Ljava/util/Map;", null, null));

        // <clinit>
        {
            MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
            cl.instructions.add(new InsnNode(Opcodes.DUP));
            cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
            cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
            cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "MYCELIAL_POSITIONS", "Ljava/util/Map;"));
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }

        // private <init>()
        {
            MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            init.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(init);
        }

        // public static Integer parseIntOrNull(String s)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "parseIntOrNull", "(Ljava/lang/String;)Ljava/lang/Integer;", null, null);
            LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/NumberFormatException"));
            m.instructions.add(lTryStart);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "decode", "(Ljava/lang/String;)Ljava/lang/Integer;", false));
            m.instructions.add(lTryEnd);
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lCatch);
            m.instructions.add(fNew(new Object[]{"java/lang/String"}, new Object[]{"java/lang/NumberFormatException"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static int aabbVolume(AABB bb)
        // Matches BlockUtils.getBlockPosInAABB(bb).size() exactly:
        //   for (double y = bb.minY; y < bb.maxY; y++) ...
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "aabbVolume", "(Lnet/minecraft/world/phys/AABB;)I", null, null);
            // ceil(max - min) if max > min else 0
            String AABB = "net/minecraft/world/phys/AABB";
            LabelNode lZero = new LabelNode(), lDxOk = new LabelNode(), lDyOk = new LabelNode(), lDzOk = new LabelNode();
            // dx = (int) Math.ceil(bb.maxX - bb.minX)
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
            m.instructions.add(new InsnNode(Opcodes.D2I));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lZero));
            // dy
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
            m.instructions.add(new InsnNode(Opcodes.D2I));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lZero));
            // dz
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
            m.instructions.add(new InsnNode(Opcodes.D2I));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lZero));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.IMUL));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.IMUL));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lZero);
            m.instructions.add(fNew(new Object[]{AABB}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public static boolean ftbPreventInteraction(BlockPos pos, Player player)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "ftbPreventInteraction", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z", null, null);
            LabelNode lReady = new LabelNode(), lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
            LabelNode lInvoke = new LabelNode(), lRetFalse = new LabelNode(), lInvTryS = new LabelNode(), lInvTryE = new LabelNode(), lInvCatch = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ReflectiveOperationException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvTryS, lInvTryE, lInvCatch, "java/lang/ReflectiveOperationException"));

            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ftbChecked", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lReady));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ftbChecked", "Z"));
            m.instructions.add(lTryStart);
            m.instructions.add(new LdcInsnNode("com.buuz135.functionalstorage.compat.ftb.FTBChunksManager"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            m.instructions.add(new LdcInsnNode("preventInteraction"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/core/BlockPos;")));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ftbMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(lTryEnd);
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lReady));
            m.instructions.add(lCatch);
            m.instructions.add(fNew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player"}, new Object[]{"java/lang/ReflectiveOperationException"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lReady);
            m.instructions.add(fNew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ftbMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            m.instructions.add(lInvTryS);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            m.instructions.add(lInvTryE);
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lInvCatch);
            m.instructions.add(fNew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player", "java/lang/reflect/Method"}, new Object[]{"java/lang/ReflectiveOperationException"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lRetFalse);
            m.instructions.add(fNew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player", "java/lang/reflect/Method"}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public static Item getAlmostUnifiedPreferred(TagKey tag)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "getAlmostUnifiedPreferred", "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/world/item/Item;", null, null);
            LabelNode lReady = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            LabelNode lRetNull = new LabelNode(), lInvS = new LabelNode(), lInvE = new LabelNode(), lInvC = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvS, lInvE, lInvC, "java/lang/Throwable"));
            // Guard LinkageError / ReflectiveOperationException via Throwable or two handlers
            m.tryCatchBlocks.clear();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/ReflectiveOperationException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/LinkageError"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvS, lInvE, lInvC, "java/lang/ReflectiveOperationException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvS, lInvE, lInvC, "java/lang/LinkageError"));

            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "auChecked", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lReady));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "auChecked", "Z"));
            m.instructions.add(lTryS);
            m.instructions.add(new LdcInsnNode("com.almostreliable.unified.api.AlmostUnified"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new LdcInsnNode("INSTANCE"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "auInstance", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new LdcInsnNode("getTagTargetItem"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/tags/TagKey;")));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "auMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(lTryE);
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lReady));
            m.instructions.add(lCatch);
            m.instructions.add(fNew(new Object[]{"net/minecraft/tags/TagKey"}, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lReady);
            m.instructions.add(fNew(new Object[]{"net/minecraft/tags/TagKey"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "auMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "auInstance", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            m.instructions.add(lInvS);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
            m.instructions.add(lInvE);
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lInvC);
            m.instructions.add(fNew(new Object[]{"net/minecraft/tags/TagKey", "java/lang/reflect/Method", "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lRetNull);
            m.instructions.add(fNew(new Object[]{"net/minecraft/tags/TagKey", "java/lang/reflect/Method", "java/lang/Object"}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static Method getDropCustomDeathLootMethod()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "getDropCustomDeathLootMethod", "()Ljava/lang/reflect/Method;", null, null);
            LabelNode lDone = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "dropLootChecked", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "dropLootChecked", "Z"));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/Mob;")));
            m.instructions.add(new LdcInsnNode("dropCustomDeathLoot"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_3));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/server/level/ServerLevel;")));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/damagesource/DamageSource;")));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/neoforged/fml/util/ObfuscationReflectionHelper", "findMethod",
                    "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "dropLootMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(lDone);
            m.instructions.add(fNew(new Object[0], new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "dropLootMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static Mob findFirstMobForCrusher(List list)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "findFirstMobForCrusher", "(Ljava/util/List;)Lnet/minecraft/world/entity/Mob;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lNull = new LabelNode(), lAnimOk = new LabelNode(), lWitherOk = new LabelNode();
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // instanceof Animal && isBaby() -> skip
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/animal/Animal"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAnimOk));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "isBaby", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            m.instructions.add(lAnimOk);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Mob"}, new Object[0]));
            // isInvulnerable() -> skip
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "isInvulnerable", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            // instanceof WitherBoss && getInvulnerableTicks() > 0 -> skip
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/boss/wither/WitherBoss"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lWitherOk));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/boss/wither/WitherBoss"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/boss/wither/WitherBoss", "getInvulnerableTicks", "()I", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFGT, lNext));
            m.instructions.add(lWitherOk);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Mob"}, new Object[0]));
            // isAlive()
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "isAlive", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNext);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Mob"}, new Object[0]));
            m.instructions.add(new IincInsnNode(1, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lNull);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static Mob findFirstMobForSlaughter(List list)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "findFirstMobForSlaughter", "(Ljava/util/List;)Lnet/minecraft/world/entity/Mob;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lNull = new LabelNode();
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "isAlive", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "isInvulnerable", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNext);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Mob"}, new Object[0]));
            m.instructions.add(new IincInsnNode(1, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lNull);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static PlantRecollectable findRecollectable(Level, BlockPos, BlockState)
        {
            String PR = "com/buuz135/industrial/api/plant/PlantRecollectable";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "findRecollectable",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)L" + PR + ";",
                    null, null);
            LabelNode lLoop = new LabelNode(), lRetNull = new LabelNode();
            Object[] loc = new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "java/util/Iterator"};
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/registry/IFRegistries", "PLANT_RECOLLECTABLES_REGISTRY", "Lnet/minecraft/core/Registry;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PR));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PR, "canBeHarvested",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lRetNull);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List buildAddonList(List base, List addons)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "buildAddonList", "(Ljava/util/List;Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode lAddAll = new LabelNode();
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List buildDrawerShapes(List connectedDrawers)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "buildDrawerShapes", "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "of", "(J)Lnet/minecraft/core/BlockPos;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "create", "(Lnet/minecraft/world/phys/AABB;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new IincInsnNode(2, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static void capQueue(List list, int max)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "capQueue", "(Ljava/util/List;I)V", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            m.instructions.add(lLoop);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "removeLast", "()Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static List getMycelialPositions(Level level)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getMycelialPositions", "(Lnet/minecraft/world/level/Level;)Ljava/util/List;", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "MYCELIAL_POSITIONS", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static void addMycelialPosition(Level level, BlockPos pos)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "addMycelialPosition", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", null, null);
            LabelNode lHave = new LabelNode(), lDone = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "MYCELIAL_POSITIONS", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "MYCELIAL_POSITIONS", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lHave);
            m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/util/List"}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lDone);
            m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/util/List"}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static ItemStack firstDisplayStack(List displays)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "firstDisplayStack", "(Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lEmpty = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/display/RecipeDisplay"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/display/RecipeDisplay", "result", "()Lnet/minecraft/world/item/crafting/display/SlotDisplay;", true));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/util/context/ContextMap", "EMPTY", "Lnet/minecraft/util/context/ContextMap;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/display/SlotDisplay", "resolveForFirstStack", "(Lnet/minecraft/util/context/ContextMap;)Lnet/minecraft/world/item/ItemStack;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNext);
            m.instructions.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}, new Object[0]));
            m.instructions.add(new IincInsnNode(1, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lEmpty);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List unwrapIngredients(List optList)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "unwrapIngredients", "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lNext);
            m.instructions.add(fNew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Optional"}, new Object[0]));
            m.instructions.add(new IincInsnNode(2, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List repeatStack(int size, ItemStack stack)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "repeatStack", "(ILnet/minecraft/world/item/ItemStack;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", "java/util/ArrayList", Opcodes.INTEGER};
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new IincInsnNode(3, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static LivingEntity firstMatchingEntity(List entities, CompoundTag expected)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "firstMatchingEntity", "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/entity/LivingEntity;", null, null);
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lNull = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "net/minecraft/nbt/CompoundTag", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/recipe/data/EntityData", "save", "(Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/nbt/CompoundTag;", false));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/nbt/NbtUtils", "compareNbt", "(Lnet/minecraft/nbt/Tag;Lnet/minecraft/nbt/Tag;Z)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNext);
            m.instructions.add(fNew(new Object[]{"java/util/List", "net/minecraft/nbt/CompoundTag", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/LivingEntity"}, new Object[0]));
            m.instructions.add(new IincInsnNode(2, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lNull);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static boolean isSafeBlockLoaded(Level level, BlockPos pos)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "isSafeBlockLoaded", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    // ---------- Patchers ----------

    static boolean patchArmoryCabinetScreen(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        if (mn == null) fail("ArmoryCabinetScreen.mouseClicked missing");
        checkButtonCompare(mn, -1, "ArmoryCabinetScreen.mouseClicked", 0, 1, 1);
        addMarker(cn);
        return true;
    }

    static boolean patchBasicContainerScreen(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mc = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        MethodNode mr = findMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
        if (mc == null || mr == null) fail("BasicContainerScreen mouse methods missing");
        checkButtonCompare(mc, -1, "BasicContainerScreen.mouseClicked", 0, 1, 1);
        checkButtonCompare(mr, -1, "BasicContainerScreen.mouseReleased", 0, 1, 1);

        // Zero-stream extractBackground: replace two stream().filter().forEach() chains with 2 plain loops
        MethodNode eb = findMethod(cn, "extractBackground", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (eb == null) fail("BasicContainerScreen.extractBackground missing");
        int streamHits = 0;
        for (AbstractInsnNode n : eb.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) streamHits++;
        }
        if (streamHits != 2) fail("BasicContainerScreen.extractBackground expected 2 List.stream(), got " + streamHits);
        // Find start of first `this.addons.stream()` (ALOAD 0; GETFIELD addons)
        AbstractInsnNode cutStart = null;
        for (AbstractInsnNode n : eb.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("addons")) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && nx instanceof MethodInsnNode mi && mi.name.equals("stream")) {
                    cutStart = p;
                    break;
                }
            }
        }
        if (cutStart == null) fail("BasicContainerScreen.extractBackground addons.stream() anchor missing");
        AbstractInsnNode ret = eb.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        if (ret == null) fail("BasicContainerScreen.extractBackground RETURN missing");
        // Remove everything from cutStart up to ret
        AbstractInsnNode cur = cutStart;
        while (cur != null && cur != ret) {
            AbstractInsnNode nxt = cur.getNext();
            eb.instructions.remove(cur);
            cur = nxt;
        }
        // Build 2 indexed loops over this.addons (locals: 0=this,1=gg,2=mouseX,3=mouseY,4=partialTicks)
        String ADDON = "com/hrznstudio/titanium/api/client/IScreenAddon";
        String SCR = cn.name;
        InsnList loops = new InsnList();
        Object[] loc = new Object[]{SCR, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        loops.add(new VarInsnNode(Opcodes.ALOAD, 0));
        loops.add(new FieldInsnNode(Opcodes.GETFIELD, SCR, "addons", "Ljava/util/List;"));
        loops.add(new VarInsnNode(Opcodes.ASTORE, 5));
        loops.add(new VarInsnNode(Opcodes.ALOAD, 5));
        loops.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        loops.add(new VarInsnNode(Opcodes.ISTORE, 7));
        for (int pass = 0; pass < 2; pass++) {
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lEnd = new LabelNode();
            loops.add(new InsnNode(Opcodes.ICONST_0));
            loops.add(new VarInsnNode(Opcodes.ISTORE, 6));
            loops.add(lLoop);
            loops.add(fNew(loc, new Object[0]));
            loops.add(new VarInsnNode(Opcodes.ILOAD, 6));
            loops.add(new VarInsnNode(Opcodes.ILOAD, 7));
            loops.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 5));
            loops.add(new VarInsnNode(Opcodes.ILOAD, 6));
            loops.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            loops.add(new TypeInsnNode(Opcodes.CHECKCAST, ADDON));
            loops.add(new VarInsnNode(Opcodes.ASTORE, 8));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 8));
            loops.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ADDON, "isBackground", "()Z", true));
            loops.add(new JumpInsnNode(pass == 0 ? Opcodes.IFEQ : Opcodes.IFNE, lNext));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 8));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 1));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 0));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 0));
            loops.add(new FieldInsnNode(Opcodes.GETFIELD, SCR, "assetProvider", "Lcom/hrznstudio/titanium/client/screen/asset/IAssetProvider;"));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 0));
            loops.add(new FieldInsnNode(Opcodes.GETFIELD, SCR, "xCenter", "I"));
            loops.add(new VarInsnNode(Opcodes.ALOAD, 0));
            loops.add(new FieldInsnNode(Opcodes.GETFIELD, SCR, "yCenter", "I"));
            loops.add(new VarInsnNode(Opcodes.ILOAD, 2));
            loops.add(new VarInsnNode(Opcodes.ILOAD, 3));
            loops.add(new VarInsnNode(Opcodes.FLOAD, 4));
            loops.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ADDON, "drawBackgroundLayer",
                    "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/gui/screens/Screen;Lcom/hrznstudio/titanium/client/screen/asset/IAssetProvider;IIIIF)V", true));
            loops.add(lNext);
            loops.add(fNew(new Object[]{SCR, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, ADDON}, new Object[0]));
            loops.add(new IincInsnNode(6, 1));
            loops.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            loops.add(lEnd);
            loops.add(fNew(loc, new Object[0]));
        }
        eb.instructions.insertBefore(ret, loops);

        // Zero-stream children()
        MethodNode ch = findMethod(cn, "children", "()Ljava/util/List;");
        if (ch == null) fail("BasicContainerScreen.children missing");
        ch.instructions.clear();
        ch.tryCatchBlocks.clear();
        ch.localVariables = null;
        LabelNode lEmpty = new LabelNode();
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen", "children", "()Ljava/util/List;", false));
        ch.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ch.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCR, "getAddons", "()Ljava/util/List;", false));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "buildAddonList", "(Ljava/util/List;Ljava/util/List;)Ljava/util/List;", false));
        ch.instructions.add(new InsnNode(Opcodes.ARETURN));
        ch.instructions.add(lEmpty);
        ch.instructions.add(fNew(new Object[]{SCR, "java/util/List"}, new Object[0]));
        ch.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ch.instructions.add(new InsnNode(Opcodes.DUP));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ch.instructions.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchScreenAddonScreen(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mc = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        MethodNode mr = findMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
        if (mc == null || mr == null) fail("ScreenAddonScreen mouse methods missing");
        checkButtonCompare(mc, -1, "ScreenAddonScreen.mouseClicked", 0, 1, 1);
        checkButtonCompare(mr, -1, "ScreenAddonScreen.mouseReleased", 0, 1, 1);
        addMarker(cn);
        return true;
    }

    static boolean patchFacingHandlerScreenAddon(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mc = findMethod(cn, "mouseClicked", "(DDI)Z");
        if (mc == null) fail("FacingHandlerScreenAddon.mouseClicked missing");
        // parameter button is local slot 5 (0=this,1-2=d,3-4=d,5=I)
        checkButtonCompare(mc, 5, "FacingHandlerScreenAddon.mouseClicked", 1, 3, 1);
        addMarker(cn);
        return true;
    }

    static boolean patchTankScreenAddonFixed(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode lam = findMethod(cn, "lambda$mouseClicked$0", "(ILnet/minecraft/nbt/CompoundTag;Lnet/neoforged/neoforge/transfer/ResourceHandler;)V");
        if (lam == null) fail("TankScreenAddon.lambda$mouseClicked$0 missing");
        // Do 1->3 FIRST, then 0->1 so the two rewrites never collide!
        checkButtonCompare(lam, 1, "TankScreenAddon.lambda$mouseClicked$0 (drain)", 1, 3, 1);
        checkButtonCompare(lam, 1, "TankScreenAddon.lambda$mouseClicked$0 (fill)", 0, 1, 1);
        addMarker(cn);
        return true;
    }

    static boolean patchItemInfinityBackpack(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "handleButtonMessage",
                "(ILnet/minecraft/world/entity/player/Player;Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/world/item/ItemStack;)V");
        if (mn == null) fail("ItemInfinityBackpack.handleButtonMessage missing");
        // Find which local slot stores `int button = compound.getIntOr("Button", 0)`
        int btnVar = -1;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && "Button".equals(l.cst)) {
                AbstractInsnNode a = nextReal(n);
                AbstractInsnNode b = a == null ? null : nextReal(a);
                AbstractInsnNode c = b == null ? null : nextReal(b);
                if (b instanceof MethodInsnNode mi && mi.name.equals("getIntOr")
                        && c instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    btnVar = vi.var;
                    break;
                }
            }
        }
        if (btnVar < 0) fail("ItemInfinityBackpack button local slot not found");
        // Do 1->3 FIRST, then 0->1 so they never collide! (button==2 stays 2!)
        checkButtonCompare(mn, btnVar, "ItemInfinityBackpack.handleButtonMessage (RMB)", 1, 3, 2);
        checkButtonCompare(mn, btnVar, "ItemInfinityBackpack.handleButtonMessage (LMB)", 0, 1, 2);
        addMarker(cn);
        return true;
    }

    static boolean patchDepthInputLambda(ClassNode cn, String label) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$addDepthInput$1", null);
        if (mn == null) fail(label + " lambda$addDepthInput$1 missing");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("decode")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode mi2 && mi2.owner.equals("java/lang/Integer") && mi2.name.equals("intValue")) {
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) fail(label + " Integer.decode().intValue() not found");
        // Clean whole-method replacement of lambda$addDepthInput$1!
        String tileDesc = mn.desc.substring(1, mn.desc.indexOf(';') + 1);
        String tileOwner = tileDesc.substring(1, tileDesc.length() - 1);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lRet = new LabelNode(), lSend = new LabelNode();
        Object[] loc = new Object[]{tileOwner, "java/lang/String"};
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode("-"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "parseIntOrNull", "(Ljava/lang/String;)Ljava/lang/Integer;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new LdcInsnNode("MiningLevel"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "putInt", "(Ljava/lang/String;I)V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/hrznstudio/titanium/Titanium", "NETWORK", "Lcom/hrznstudio/titanium/network/NetworkHandler;"));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/hrznstudio/titanium/network/messages/ButtonClickNetworkMessage"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/hrznstudio/titanium/network/locator/instance/TileEntityLocatorInstance"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tileOwner, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/hrznstudio/titanium/network/locator/instance/TileEntityLocatorInstance", "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 5487));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/hrznstudio/titanium/network/messages/ButtonClickNetworkMessage", "<init>", "(Lcom/hrznstudio/titanium/network/locator/LocatorInstance;ILnet/minecraft/nbt/CompoundTag;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hrznstudio/titanium/network/NetworkHandler", "sendToServer", "(Lcom/hrznstudio/titanium/network/Message;)V", false));
        mn.instructions.add(lRet);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchOreLaserBaseTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. Fix processRecipe: replace stream().filter().collect() + BUGGY entities.getFirst() with OalgoTitaniumAuditHelper.firstMatchingEntity(entities, data)
        MethodNode pr = findMethod(cn, "processRecipe", "(Lcom/buuz135/industrial/recipe/LaserDrillOreRecipe;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/util/random/Weighted;");
        if (pr == null) fail("OreLaserBaseTile.processRecipe missing");
        int sCount = 0;
        for (AbstractInsnNode n : pr.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) sCount++;
        }
        if (sCount != 1) fail("OreLaserBaseTile.processRecipe expected 1 List.stream(), got " + sCount);
        pr.instructions.clear();
        pr.tryCatchBlocks.clear();
        pr.localVariables = null;
        String RECIPE = "com/buuz135/industrial/recipe/LaserDrillOreRecipe";
        String ED = "com/buuz135/industrial/recipe/data/EntityData";
        LabelNode lExec = new LabelNode(), lNull = new LabelNode(), lRetNull2 = new LabelNode();
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPE, "entityData", "Ljava/util/Optional;"));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lExec));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pr.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        pr.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/LivingEntity;")));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "bounds", "()Lnet/minecraft/world/phys/AABB;", false));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        // Keep exact entityData.getEntity().test(entity.getType()) predicate via existing lambda$processRecipe$0!
        // Check descriptor of lambda$processRecipe$0 first
        MethodNode lam0 = findMethod(cn, "lambda$processRecipe$0", "(Lcom/buuz135/industrial/recipe/LaserDrillOreRecipe;Lnet/minecraft/world/entity/LivingEntity;)Z");
        if (lam0 == null) fail("OreLaserBaseTile.lambda$processRecipe$0 missing");
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        pr.instructions.add(new InvokeDynamicInsnNode("test",
                "(L" + RECIPE + ";)Ljava/util/function/Predicate;", bsm,
                Type.getType("(Ljava/lang/Object;)Z"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "lambda$processRecipe$0", lam0.desc, false),
                Type.getType("(Lnet/minecraft/world/entity/LivingEntity;)Z")));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;", false));
        pr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNull));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPE, "entityData", "Ljava/util/Optional;"));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        pr.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ED));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ED, "getData", "()Lnet/minecraft/nbt/CompoundTag;", false));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstMatchingEntity",
                "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/entity/LivingEntity;", false));
        pr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull2));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getHealth", "()F", false));
        pr.instructions.add(new LdcInsnNode(5.0F));
        pr.instructions.add(new InsnNode(Opcodes.FCMPG));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRetNull2));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "damageSources", "()Lnet/minecraft/world/damagesource/DamageSources;", false));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/damagesource/DamageSources", "generic", "()Lnet/minecraft/world/damagesource/DamageSource;", false));
        pr.instructions.add(new LdcInsnNode(5.0F));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "hurt", "(Lnet/minecraft/world/damagesource/DamageSource;F)V", false));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "executeRecipe", "(L" + RECIPE + ";)Lnet/minecraft/util/random/Weighted;", false));
        pr.instructions.add(new InsnNode(Opcodes.ARETURN));
        pr.instructions.add(lNull);
        pr.instructions.add(fNew(new Object[]{cn.name, RECIPE, "net/minecraft/world/phys/shapes/VoxelShape", "java/util/List"}, new Object[0]));
        pr.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        pr.instructions.add(new InsnNode(Opcodes.ARETURN));
        pr.instructions.add(lRetNull2);
        pr.instructions.add(fNew(new Object[]{cn.name, RECIPE, "net/minecraft/world/phys/shapes/VoxelShape", "java/util/List", "net/minecraft/world/entity/LivingEntity"}, new Object[0]));
        pr.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        pr.instructions.add(new InsnNode(Opcodes.ARETURN));
        pr.instructions.add(lExec);
        pr.instructions.add(fNew(new Object[]{cn.name, RECIPE, "net/minecraft/world/phys/shapes/VoxelShape"}, new Object[0]));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "executeRecipe", "(L" + RECIPE + ";)Lnet/minecraft/util/random/Weighted;", false));
        pr.instructions.add(new InsnNode(Opcodes.ARETURN));

        // 2. Replace onWork() stream with zero-stream loop
        MethodNode ow = findMethod(cn, "onWork", "()V");
        if (ow == null) fail("OreLaserBaseTile.onWork missing");
        ow.instructions.clear();
        ow.tryCatchBlocks.clear();
        ow.localVariables = null;
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lPick = new LabelNode();
        Object[] owLoc = new Object[]{cn.name, "net/minecraft/world/phys/shapes/VoxelShape", "java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "output", "Lcom/hrznstudio/titanium/component/inventory/SidedInventoryComponent;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/utils/ItemStackUtils", "isInventoryFull", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;)Z", false));
        ow.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ow.instructions.add(new LdcInsnNode(-1.0D));
        ow.instructions.add(new InsnNode(Opcodes.DCONST_0));
        ow.instructions.add(new LdcInsnNode(-1.0D));
        ow.instructions.add(new LdcInsnNode(2.0D));
        ow.instructions.add(new LdcInsnNode(3.0D));
        ow.instructions.add(new LdcInsnNode(2.0D));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "box", "(DDDDDD)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        ow.instructions.add(new InsnNode(Opcodes.I2D));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        ow.instructions.add(new InsnNode(Opcodes.ICONST_1));
        ow.instructions.add(new InsnNode(Opcodes.ISUB));
        ow.instructions.add(new InsnNode(Opcodes.I2D));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        ow.instructions.add(new InsnNode(Opcodes.I2D));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "move", "(DDD)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/module/ModuleCore", "LASER_DRILL_TYPE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        ow.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeType"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/hrznstudio/titanium/util/RecipeUtil", "getRecipes", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ow.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ow.instructions.add(new InsnNode(Opcodes.DUP));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ow.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ow.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ow.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // Cache dimType & biome once outside the recipe loop!
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimensionType", "()Lnet/minecraft/world/level/dimension/DimensionType;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        Object[] owLoc2 = new Object[]{cn.name, "net/minecraft/world/phys/shapes/VoxelShape", "java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/dimension/DimensionType", "net/minecraft/core/Holder"};
        ow.instructions.add(lLoop);
        ow.instructions.add(fNew(owLoc2, new Object[0]));
        ow.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ow.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ow.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPick));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ow.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ow.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPE, "rarity", "Ljava/util/List;"));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "miningDepth", "I"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/recipe/LaserDrillRarity", "getValidRarity",
                "(Lnet/minecraft/world/level/Level;Ljava/util/List;Lnet/minecraft/world/level/dimension/DimensionType;Lnet/minecraft/core/Holder;I)Lcom/buuz135/industrial/recipe/LaserDrillRarity;", false));
        ow.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "processRecipe",
                "(L" + RECIPE + ";Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/util/random/Weighted;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ow.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ow.instructions.add(new InsnNode(Opcodes.POP));
        ow.instructions.add(lNext);
        ow.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/world/phys/shapes/VoxelShape", "java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/dimension/DimensionType", "net/minecraft/core/Holder", RECIPE}, new Object[0]));
        ow.instructions.add(new IincInsnNode(4, 1));
        ow.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ow.instructions.add(lPick);
        ow.instructions.add(fNew(owLoc2, new Object[0]));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        ow.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/random/WeightedList", "of", "(Ljava/util/List;)Lnet/minecraft/util/random/WeightedList;", false));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/util/random/WeightedList", "getRandomOrThrow", "(Lnet/minecraft/util/RandomSource;)Ljava/lang/Object;", false));
        ow.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        ow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ow.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "output", "Lcom/hrznstudio/titanium/component/inventory/SidedInventoryComponent;"));
        ow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ow.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ow.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        ow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "insertItemReturnRemaining",
                "(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/minecraft/world/item/ItemStack;ZLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)Lnet/minecraft/world/item/ItemStack;", false));
        ow.instructions.add(new InsnNode(Opcodes.POP));
        ow.instructions.add(lRet);
        ow.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        ow.instructions.add(new InsnNode(Opcodes.RETURN));

        // 3. Guard executeRecipe empty ingredientStacks array
        MethodNode er = findMethod(cn, "executeRecipe", "(Lcom/buuz135/industrial/recipe/LaserDrillOreRecipe;)Lnet/minecraft/util/random/Weighted;");
        if (er == null) fail("OreLaserBaseTile.executeRecipe missing");
        boolean guarded = false;
        for (AbstractInsnNode n : er.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/buuz135/industrial/utils/CraftingUtils") && mi.name.equals("ingredientStacks")) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_0 && n2 != null && n2.getOpcode() == Opcodes.AALOAD) {
                    // Replace [0] access with safe check returning null if length == 0
                    LabelNode lHas = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new InsnNode(Opcodes.DUP));
                    g.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    g.add(new JumpInsnNode(Opcodes.IFGT, lHas));
                    g.add(new InsnNode(Opcodes.POP));
                    g.add(new InsnNode(Opcodes.ACONST_NULL));
                    g.add(new InsnNode(Opcodes.ARETURN));
                    g.add(lHas);
                    // Wait: stack at lHas must match analyzer (need FrameNode with [this, recipe, rarity, weight, stack])
                    // Let's keep executeRecipe guard minimal with a helper? Even simpler: inspect stack locals or use F_SAME1!
                    // Actually, let's check if safeFirstStack helper is cleaner:
                    er.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstItemOrEmpty", "([Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
                    er.instructions.remove(n1);
                    er.instructions.remove(n2);
                    guarded = true;
                    break;
                }
            }
        }
        if (!guarded) fail("OreLaserBaseTile.executeRecipe fallback [0] not found");

        addMarker(cn);
        return true;
    }

    static boolean patchFluidLaserBaseTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode ow = findMethod(cn, "onWork", "()V");
        if (ow == null) fail("FluidLaserBaseTile.onWork missing");
        int hits = 0;
        for (AbstractInsnNode n : ow.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/buuz135/industrial/utils/FluidUtils") && mi.name.equals("ingredientStacks")) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_0 && n2 != null && n2.getOpcode() == Opcodes.AALOAD) {
                    ow.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstFluidOrEmpty",
                            "([Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/neoforged/neoforge/fluids/FluidStack;", false));
                    ow.instructions.remove(n1);
                    ow.instructions.remove(n2);
                    hits++;
                }
            }
        }
        if (hits != 2) fail("FluidLaserBaseTile.onWork expected 2 ingredientStacks[0], got " + hits);
        addMarker(cn);
        return true;
    }

    static void addFirstStackHelpers(ClassNode helperCn) {
        // firstItemOrEmpty(ItemStack[]) -> ItemStack
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "firstItemOrEmpty",
                    "([Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", null, null);
            LabelNode lEmpty = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.AALOAD));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lEmpty);
            m.instructions.add(fNew(new Object[]{"[Lnet/minecraft/world/item/ItemStack;"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            helperCn.methods.add(m);
        }
        // firstFluidOrEmpty(FluidStack[]) -> FluidStack
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "firstFluidOrEmpty",
                    "([Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/neoforged/neoforge/fluids/FluidStack;", null, null);
            LabelNode lEmpty = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.AALOAD));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lEmpty);
            m.instructions.add(fNew(new Object[]{"[Lnet/neoforged/neoforge/fluids/FluidStack;"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/fluids/FluidStack", "EMPTY", "Lnet/neoforged/neoforge/fluids/FluidStack;"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            helperCn.methods.add(m);
        }
    }

    static boolean patchCompactingUtil(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode fl = findMethod(cn, "findLowerTier", "(Lnet/minecraft/world/item/ItemStack;)Lcom/buuz135/functionalstorage/util/CompactingUtil$Result;");
        if (fl == null) fail("CompactingUtil.findLowerTier missing");
        // 1. Replace HashMap -> IdentityHashMap
        int hm = 0;
        for (AbstractInsnNode n : fl.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                ti.desc = "java/util/IdentityHashMap";
                hm++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                mi.owner = "java/util/IdentityHashMap";
                hm++;
            }
        }
        if (hm != 2) fail("CompactingUtil.findLowerTier expected HashMap NEW+<init>, got " + hm);

        // 2. Replace display().stream()...orElse(EMPTY) with OalgoTitaniumAuditHelper.firstDisplayStack(display())
        //    and getIngredients().stream().flatMap(...).toList() with unwrapIngredients(getIngredients())
        boolean repDisp = false, repIng = false;
        for (AbstractInsnNode n : fl.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("display") && mi.owner.equals("net/minecraft/world/item/crafting/ShapedRecipe")) {
                // scan forward to orElse(EMPTY)
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/Optional") && m2.name.equals("orElse"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        fl.instructions.remove(cur);
                        cur = nx;
                    }
                    fl.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstDisplayStack", "(Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;", false));
                    repDisp = true;
                }
            }
            if (n instanceof MethodInsnNode mi && mi.name.equals("getIngredients") && mi.owner.equals("net/minecraft/world/item/crafting/ShapedRecipe")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        fl.instructions.remove(cur);
                        cur = nx;
                    }
                    fl.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "unwrapIngredients", "(Ljava/util/List;)Ljava/util/List;", false));
                    repIng = true;
                }
            }
        }
        if (!repDisp || !repIng) fail("CompactingUtil.findLowerTier stream replacements failed disp=" + repDisp + " ing=" + repIng);

        // 3. Replace createContainerAndFill IntStream with helper repeatStack
        MethodNode cc = findMethod(cn, "createContainerAndFill", "(ILnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/crafting/CraftingInput;");
        if (cc == null) fail("CompactingUtil.createContainerAndFill missing");
        cc.instructions.clear();
        cc.tryCatchBlocks.clear();
        cc.localVariables = null;
        cc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cc.instructions.add(new InsnNode(Opcodes.IMUL));
        cc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "repeatStack", "(ILnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
        cc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/crafting/CraftingInput", "of", "(IILjava/util/List;)Lnet/minecraft/world/item/crafting/CraftingInput;", false));
        cc.instructions.add(new InsnNode(Opcodes.ARETURN));

        // 4. Add missing jump to loop continuation after IGNORE_CRAFTING_CHECK in findLowerTier
        // Anchor: GETSTATIC StorageTags.IGNORE_CRAFTING_CHECK -> invoke is -> IFEQ -> add + put + POP
        boolean fixedSkip = false;
        for (AbstractInsnNode n : fl.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("com/buuz135/functionalstorage/util/StorageTags")
                    && fi.name.equals("IGNORE_CRAFTING_CHECK")) {
                AbstractInsnNode cur = n;
                JumpInsnNode ifeq = null;
                for (int k = 0; k < 5 && cur != null; k++) {
                    if (cur.getOpcode() == Opcodes.IFEQ) { ifeq = (JumpInsnNode) cur; break; }
                    cur = nextReal(cur);
                }
                if (ifeq != null && ifeq.label != null) {
                    // Find the `if (match.isEmpty()) continue;` jump target right before IGNORE_CRAFTING_CHECK (label 423)
                    LabelNode loopContinue = null;
                    AbstractInsnNode back = n;
                    for (int k = 0; k < 15 && back != null; k++) {
                        if (back instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                            loopContinue = j.label;
                            break;
                        }
                        back = prevReal(back);
                    }
                    if (loopContinue != null) {
                        fl.instructions.insertBefore(ifeq.label, new JumpInsnNode(Opcodes.GOTO, loopContinue));
                        fixedSkip = true;
                        break;
                    }
                }
            }
        }
        if (!fixedSkip) fail("CompactingUtil.findLowerTier IGNORE_CRAFTING_CHECK continue anchor not found");

        addMarker(cn);
        return true;
    }

    static boolean patchConveyorSplittingUpgrade(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. update(): zero-alloc reverse loop removing null/removed/out-of-box entities (fixes memory leak!)
        MethodNode upd = findMethod(cn, "update", "()V");
        if (upd == null) fail("ConveyorSplittingUpgrade.update missing");
        upd.instructions.clear();
        upd.tryCatchBlocks.clear();
        upd.localVariables = null;
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lRem = new LabelNode(), lNext = new LabelNode();
        Object[] loc = new Object[]{cn.name, "net/minecraft/world/phys/AABB", Opcodes.INTEGER};
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/buuz135/industrial/api/conveyor/ConveyorUpgrade", "update", "()V", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "handlingEntities", "Ljava/util/List;"));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "toAabbs", "()Ljava/util/List;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        upd.instructions.add(new InsnNode(Opcodes.ICONST_0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        upd.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/AABB"));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "move", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/AABB;", false));
        upd.instructions.add(new LdcInsnNode(0.04D));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "handlingEntities", "Ljava/util/List;"));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        upd.instructions.add(new InsnNode(Opcodes.ICONST_1));
        upd.instructions.add(new InsnNode(Opcodes.ISUB));
        upd.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        upd.instructions.add(lLoop);
        upd.instructions.add(fNew(loc, new Object[0]));
        upd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "handlingEntities", "Ljava/util/List;"));
        upd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        upd.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        upd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        upd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRem));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isRemoved", "()Z", false));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRem));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "intersects", "(Lnet/minecraft/world/phys/AABB;)Z", false));
        upd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        upd.instructions.add(lRem);
        upd.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/world/phys/AABB", Opcodes.INTEGER, "java/lang/Integer", Opcodes.TOP, "net/minecraft/world/entity/Entity"}, new Object[0]));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "handlingEntities", "Ljava/util/List;"));
        upd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
        upd.instructions.add(new InsnNode(Opcodes.POP));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getContainer", "()Lcom/buuz135/industrial/api/IBlockContainer;", false));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/buuz135/industrial/api/IBlockContainer", "getEntityFilter", "()Ljava/util/List;", true));
        upd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        upd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
        upd.instructions.add(new InsnNode(Opcodes.POP));
        upd.instructions.add(lNext);
        upd.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/world/phys/AABB", Opcodes.INTEGER, "java/lang/Integer", Opcodes.TOP, "net/minecraft/world/entity/Entity"}, new Object[0]));
        upd.instructions.add(new IincInsnNode(2, -1));
        upd.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        upd.instructions.add(lRet);
        upd.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        upd.instructions.add(new InsnNode(Opcodes.RETURN));

        // 2. deserializeNBT: guard null Direction.byName(...) -> this.getSide()
        MethodNode dn = findMethod(cn, "deserializeNBT", "(Lnet/minecraft/core/HolderGetter$Provider;Lnet/minecraft/nbt/CompoundTag;)V");
        if (dn == null) fail("ConveyorSplittingUpgrade.deserializeNBT missing");
        boolean guardedDir = false;
        for (AbstractInsnNode n : dn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("nextFacing")) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                g.add(new InsnNode(Opcodes.POP));
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSide", "()Lnet/minecraft/core/Direction;", false));
                g.add(lOk);
                g.add(fNew(new Object[]{cn.name, "net/minecraft/core/HolderGetter$Provider", "net/minecraft/nbt/CompoundTag"}, new Object[]{cn.name, "net/minecraft/core/Direction"}));
                dn.instructions.insertBefore(n, g);
                guardedDir = true;
                break;
            }
        }
        if (!guardedDir) fail("ConveyorSplittingUpgrade.deserializeNBT nextFacing PUTFIELD missing");

        addMarker(cn);
        return true;
    }

    static boolean patchTransporterItemType(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. Clamp extractSlot >= origin.size() to 0 right before origin.getResource(this.extractSlot)
        MethodNode upd = findMethod(cn, "update", "()V");
        if (upd == null) fail("TransporterItemType.update missing");
        boolean clamped = false;
        // Clean helper call `this.extractSlot = clampSlot(this.extractSlot, origin.size());` (no FrameNodes needed)
        for (AbstractInsnNode n : upd.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("extractSlot")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode mi && mi.name.equals("getResource")) {
                    AbstractInsnNode aloadThis = prevReal(n);
                    AbstractInsnNode aloadOrigin = aloadThis == null ? null : prevReal(aloadThis);
                    if (aloadOrigin instanceof VarInsnNode vo && vo.getOpcode() == Opcodes.ALOAD) {
                        InsnList c = new InsnList();
                        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "extractSlot", "I"));
                        c.add(new VarInsnNode(Opcodes.ALOAD, vo.var));
                        c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "size", "()I", true));
                        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "clampSlot", "(II)I", false));
                        c.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "extractSlot", "I"));
                        upd.instructions.insertBefore(aloadOrigin, c);
                        clamped = true;
                        break;
                    }
                }
            }
        }
        if (!clamped) fail("TransporterItemType.update extractSlot clamp anchor missing");

        // 2. findSlot: fetch ItemUtil.getStack(origin, i) once instead of 3x
        MethodNode fs = findMethod(cn, "findSlot", null);
        if (fs == null) fail("TransporterItemType.findSlot missing");
        fs.instructions.clear();
        fs.tryCatchBlocks.clear();
        fs.localVariables = null;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lZero = new LabelNode();
        Object[] fsLoc = new Object[]{cn.name, "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/ResourceHandler", cn.name, Opcodes.INTEGER};
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "extractSlot", "I"));
        fs.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        fs.instructions.add(lLoop);
        fs.instructions.add(fNew(fsLoc, new Object[0]));
        fs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "size", "()I", true));
        fs.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lZero));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "getStack",
                "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)Lnet/minecraft/world/item/ItemStack;", false));
        fs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        fs.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFilter", "()Lcom/buuz135/industrial/proxy/block/filter/RegulatorFilter;", false));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/buuz135/industrial/proxy/block/filter/RegulatorFilter", "canExtract",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        fs.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFilter", "()Lcom/buuz135/industrial/proxy/block/filter/RegulatorFilter;", false));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/buuz135/industrial/proxy/block/filter/RegulatorFilter", "canInsert",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        fs.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fs.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "extractSlot", "I"));
        fs.instructions.add(new InsnNode(Opcodes.RETURN));
        fs.instructions.add(lNext);
        fs.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/ResourceHandler", cn.name, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}, new Object[0]));
        fs.instructions.add(new IincInsnNode(4, 1));
        fs.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        fs.instructions.add(lZero);
        fs.instructions.add(fNew(fsLoc, new Object[0]));
        fs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fs.instructions.add(new InsnNode(Opcodes.ICONST_0));
        fs.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "extractSlot", "I"));
        fs.instructions.add(new InsnNode(Opcodes.RETURN));

        // 3. Cap queue at 6 in handleRenderSync
        patchTransporterCapQueue(cn);
        addMarker(cn);
        return true;
    }

    static boolean patchTransporterFluidType(ClassNode cn) {
        if (hasMarker(cn)) return false;
        patchTransporterCapQueue(cn);
        addMarker(cn);
        return true;
    }

    static void patchTransporterCapQueue(ClassNode cn) {
        MethodNode hrs = findMethod(cn, "handleRenderSync", "(Lnet/minecraft/core/Direction;Lnet/minecraft/nbt/CompoundTag;)V");
        if (hrs == null) fail(cn.name + ".handleRenderSync missing");
        AbstractInsnNode ret = hrs.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        if (ret == null) fail(cn.name + ".handleRenderSync RETURN missing");
        InsnList cap = new InsnList();
        cap.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cap.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "queue", "Ljava/util/HashMap;"));
        cap.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cap.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        cap.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        cap.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        cap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "capQueue", "(Ljava/util/List;I)V", false));
        hrs.instructions.insertBefore(ret, cap);
    }

    static void addClampSlotHelper(ClassNode helperCn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "clampSlot", "(II)I", null, null);
        LabelNode lZero = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFLT, lZero));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lZero));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lZero);
        m.instructions.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        helperCn.methods.add(m);
    }

    static boolean patchMycelialReactorTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // Replace serverTick body tail (after super.serverTick) with addMycelialPosition(this.level, this.worldPosition)
        MethodNode st = findMethod(cn, "serverTick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/buuz135/industrial/block/generator/tile/MycelialReactorTile;)V");
        if (st == null) fail("MycelialReactorTile.serverTick missing");
        st.instructions.clear();
        st.tryCatchBlocks.clear();
        st.localVariables = null;
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                "com/buuz135/industrial/block/tile/IndustrialGeneratorTile", "serverTick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/hrznstudio/titanium/block/tile/GeneratorTile;)V", false));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "addMycelialPosition",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", false));
        st.instructions.add(new InsnNode(Opcodes.RETURN));

        // Replace lambda$static$0 with null-safe WeakHashMap lookup (zero alloc when empty!)
        MethodNode lam = findMethod(cn, "lambda$static$0", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (lam == null) fail("MycelialReactorTile.lambda$static$0 missing");
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        Object[] loc = new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getMycelialPositions", "(Lnet/minecraft/world/level/Level;)Ljava/util/List;", false));
        lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lam.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        lam.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        lam.instructions.add(new InsnNode(Opcodes.ICONST_0));
        lam.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        lam.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        lam.instructions.add(lLoop);
        lam.instructions.add(fNew(loc, new Object[0]));
        lam.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        lam.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        lam.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lam.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        lam.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        lam.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        lam.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
        lam.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        lam.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        lam.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "owner", "Ljava/lang/String;"));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lam.instructions.add(new InsnNode(Opcodes.ICONST_0));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/worlddata/MycelialDataManager",
                "getReactorAvailable", "(Ljava/lang/String;Lnet/minecraft/world/level/Level;Z)Ljava/util/List;", false));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        lam.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/block/generator/mycelial/IMycelialGeneratorType", "TYPES", "Ljava/util/List;"));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        lam.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        lam.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "owner", "Ljava/lang/String;"));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lam.instructions.add(new InsnNode(Opcodes.ICONST_1));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/worlddata/MycelialDataManager",
                "getReactorAvailable", "(Ljava/lang/String;Lnet/minecraft/world/level/Level;Z)Ljava/util/List;", false));
        lam.instructions.add(new InsnNode(Opcodes.POP));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        lam.instructions.add(new InsnNode(Opcodes.ICONST_1));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setCanWork", "(Z)V", false));
        lam.instructions.add(lNext);
        lam.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos"}, new Object[0]));
        lam.instructions.add(new IincInsnNode(3, 1));
        lam.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        lam.instructions.add(lDone);
        lam.instructions.add(fNew(loc, new Object[0]));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        lam.instructions.add(lRet);
        lam.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level", "java/util/List"}, new Object[0]));
        lam.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchDissolutionChamberTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "checkForRecipe", "()V");
        if (mn == null) fail("DissolutionChamberTile.checkForRecipe missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String R = "com/buuz135/industrial/recipe/DissolutionChamberRecipe";
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lNull = new LabelNode();
        Object[] loc = new Object[]{cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        LabelNode lS = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isServer", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentRecipe", "L" + R + ";"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lS));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentRecipe", "L" + R + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "input", "Lcom/hrznstudio/titanium/component/bundle/LockableInventoryBundle;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hrznstudio/titanium/component/bundle/LockableInventoryBundle", "getInventory", "()Lcom/hrznstudio/titanium/component/inventory/InventoryComponent;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inputFluid", "Lcom/hrznstudio/titanium/component/fluid/SidedFluidTankComponent;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, R, "matches", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lcom/hrznstudio/titanium/component/fluid/FluidTankComponent;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lS));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.add(lS);
        mn.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/module/ModuleCore", "DISSOLUTION_TYPE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeType"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/hrznstudio/titanium/util/RecipeUtil", "getRecipes", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        mn.instructions.add(lLoop);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, R));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "input", "Lcom/hrznstudio/titanium/component/bundle/LockableInventoryBundle;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hrznstudio/titanium/component/bundle/LockableInventoryBundle", "getInventory", "()Lcom/hrznstudio/titanium/component/inventory/InventoryComponent;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inputFluid", "Lcom/hrznstudio/titanium/component/fluid/SidedFluidTankComponent;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, R, "matches", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lcom/hrznstudio/titanium/component/fluid/FluidTankComponent;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentRecipe", "L" + R + ";"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.add(lNext);
        mn.instructions.add(fNew(new Object[]{cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, R}, new Object[0]));
        mn.instructions.add(new IincInsnNode(2, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lNull);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentRecipe", "L" + R + ";"));
        mn.instructions.add(lRet);
        mn.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchItemControllableDrawerTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "preventInteraction", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z");
        if (mn == null) fail("ItemControllableDrawerTile.preventInteraction missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lFalse = new LabelNode();
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        mn.instructions.add(new LdcInsnNode("ftbchunks"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "isLoaded", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "ftbPreventInteraction", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lFalse);
        mn.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player"}, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchAlmostUnifiedAdapter(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getPreferredItemForTag", "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/world/item/Item;");
        if (mn == null) fail("AlmostUnifiedAdapter$Adapter.getPreferredItemForTag missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getAlmostUnifiedPreferred", "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/world/item/Item;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchMobCrusherTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. Replace per-instance ObfuscationReflectionHelper.findMethod in <init> with cached static helper
        MethodNode init = findMethod(cn, "<init>", null);
        if (init == null) fail("MobCrusherTile.<init> missing");
        boolean replacedFind = false;
        for (AbstractInsnNode n : init.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/fml/util/ObfuscationReflectionHelper") && mi.name.equals("findMethod")) {
                // Find the LDC Mob.class right before it (11 insns back)
                AbstractInsnNode cur = n;
                LdcInsnNode mobLdc = null;
                for (int k = 0; k < 20 && cur != null; k++) {
                    if (cur instanceof LdcInsnNode l && l.cst instanceof Type t && t.getInternalName().equals("net/minecraft/world/entity/Mob")) {
                        mobLdc = l;
                        break;
                    }
                    cur = cur.getPrevious();
                }
                if (mobLdc != null) {
                    AbstractInsnNode c = mobLdc;
                    while (c != n) {
                        AbstractInsnNode nx = c.getNext();
                        init.instructions.remove(c);
                        c = nx;
                    }
                    init.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getDropCustomDeathLootMethod", "()Ljava/lang/reflect/Method;", false));
                    replacedFind = true;
                    break;
                }
            }
        }
        if (!replacedFind) fail("MobCrusherTile.<init> findMethod anchor missing");

        // 2. Replace work() stream pipeline with OalgoTitaniumAuditHelper.findFirstMobForCrusher
        MethodNode work = findMethod(cn, "work", "()Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction;");
        if (work == null) fail("MobCrusherTile.work missing");
        boolean replacedStream = false;
        for (AbstractInsnNode n : work.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/List"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    // Store single Mob directly? Easier: inspect store right after end (ASTORE mobsVar), then find GET(0) and replace check!
                    // Actually, replace entire work() cleanly:
                    replacedStream = true;
                    break;
                }
            }
        }
        if (!replacedStream) fail("MobCrusherTile.work stream missing");
        work.instructions.clear();
        work.tryCatchBlocks.clear();
        work.localVariables = null;
        LabelNode lNoWork = new LabelNode(), lInstant = new LabelNode();
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/config/machine/agriculturehusbandry/MobCrusherConfig", "powerPerOperation", "I"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "hasEnergy", "(I)Z", false));
        work.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoWork));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        work.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/Mob;")));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorkingArea", "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "bounds", "()Lnet/minecraft/world/phys/AABB;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findFirstMobForCrusher", "(Ljava/util/List;)Lnet/minecraft/world/entity/Mob;", false));
        work.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNoWork));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getUuid", "()Ljava/lang/String;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/IndustrialForegoing", "getFakePlayer",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/String;)Lnet/neoforged/neoforge/common/util/FakePlayer;", false));
        work.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getType", "()Lnet/minecraft/world/entity/EntityType;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "builtInRegistryHolder", "()Lnet/minecraft/core/Holder$Reference;", false));
        work.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/utils/IndustrialTags$EntityTypes", "MOB_CRUSHER_INSTANT_KILL_BLACKLIST", "Lnet/minecraft/tags/TagKey;"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        work.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lInstant));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "damage",
                "(Lnet/minecraft/world/entity/Mob;Lnet/neoforged/neoforge/common/util/FakePlayer;)Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction;", false));
        work.instructions.add(new InsnNode(Opcodes.ARETURN));
        work.instructions.add(lInstant);
        work.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/Mob", "net/neoforged/neoforge/common/util/FakePlayer"}, new Object[0]));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "instantKill",
                "(Lnet/minecraft/world/entity/Mob;Lnet/neoforged/neoforge/common/util/FakePlayer;)Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction;", false));
        work.instructions.add(new InsnNode(Opcodes.ARETURN));
        work.instructions.add(lNoWork);
        work.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        work.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction"));
        work.instructions.add(new InsnNode(Opcodes.DUP));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new InsnNode(Opcodes.FCONST_1));
        work.instructions.add(new InsnNode(Opcodes.ICONST_0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction", "<init>", "(Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile;FI)V", false));
        work.instructions.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchSlaughterFactoryTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode work = findMethod(cn, "work", "()Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction;");
        if (work == null) fail("SlaughterFactoryTile.work missing");
        work.instructions.clear();
        work.tryCatchBlocks.clear();
        work.localVariables = null;
        LabelNode lNoWork = new LabelNode();
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "powerPerOperation", "I"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "hasEnergy", "(I)Z", false));
        work.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoWork));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        work.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/Mob;")));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorkingArea", "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "bounds", "()Lnet/minecraft/world/phys/AABB;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findFirstMobForSlaughter", "(Ljava/util/List;)Lnet/minecraft/world/entity/Mob;", false));
        work.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNoWork));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getHealth", "()F", false));
        work.instructions.add(new VarInsnNode(Opcodes.FSTORE, 2));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/Entity$RemovalReason", "KILLED", "Lnet/minecraft/world/entity/Entity$RemovalReason;"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V", false));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "isAlive", "()Z", false));
        work.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNoWork));
        // meat fluid (compute amount into local 3 before NEW FluidStack so stack frames stay trivial)
        LabelNode lNotAnim1 = new LabelNode(), lIns1 = new LabelNode(), lNotAnim2 = new LabelNode(), lIns2 = new LabelNode();
        Object[] loc = new Object[]{cn.name, "net/minecraft/world/entity/Mob", Opcodes.FLOAT};
        Object[] locAmt = new Object[]{cn.name, "net/minecraft/world/entity/Mob", Opcodes.FLOAT, Opcodes.INTEGER};
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/animal/Animal"));
        work.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotAnim1));
        work.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        work.instructions.add(new InsnNode(Opcodes.F2I));
        work.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        work.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIns1));
        work.instructions.add(lNotAnim1);
        work.instructions.add(fNew(loc, new Object[0]));
        work.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        work.instructions.add(new InsnNode(Opcodes.F2I));
        work.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        work.instructions.add(new InsnNode(Opcodes.IMUL));
        work.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        work.instructions.add(lIns1);
        work.instructions.add(fNew(locAmt, new Object[0]));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "meat", "Lcom/hrznstudio/titanium/component/fluid/SidedFluidTankComponent;"));
        work.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/neoforged/neoforge/fluids/FluidStack"));
        work.instructions.add(new InsnNode(Opcodes.DUP));
        work.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/module/ModuleCore", "MEAT", "Lcom/hrznstudio/titanium/fluid/TitaniumFluidInstance;"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hrznstudio/titanium/fluid/TitaniumFluidInstance", "getSourceFluid", "()Lnet/neoforged/neoforge/registries/DeferredHolder;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        work.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        work.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/neoforged/neoforge/fluids/FluidStack", "<init>", "(Lnet/minecraft/world/level/material/Fluid;I)V", false));
        work.instructions.add(new InsnNode(Opcodes.ICONST_0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/utils/FluidUtils", "insertForced", "(Lcom/hrznstudio/titanium/component/fluid/FluidTankComponent;Lnet/neoforged/neoforge/fluids/FluidStack;Z)I", false));
        work.instructions.add(new InsnNode(Opcodes.POP));
        // pink slime fluid
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        work.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/animal/Animal"));
        work.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotAnim2));
        work.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        work.instructions.add(new LdcInsnNode(20.0F));
        work.instructions.add(new InsnNode(Opcodes.FMUL));
        work.instructions.add(new InsnNode(Opcodes.F2I));
        work.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        work.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIns2));
        work.instructions.add(lNotAnim2);
        work.instructions.add(fNew(locAmt, new Object[0]));
        work.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        work.instructions.add(new InsnNode(Opcodes.F2I));
        work.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        work.instructions.add(lIns2);
        work.instructions.add(fNew(locAmt, new Object[0]));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pinkSlime", "Lcom/hrznstudio/titanium/component/fluid/SidedFluidTankComponent;"));
        work.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/neoforged/neoforge/fluids/FluidStack"));
        work.instructions.add(new InsnNode(Opcodes.DUP));
        work.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/buuz135/industrial/module/ModuleCore", "PINK_SLIME", "Lcom/hrznstudio/titanium/fluid/TitaniumFluidInstance;"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hrznstudio/titanium/fluid/TitaniumFluidInstance", "getSourceFluid", "()Lnet/neoforged/neoforge/registries/DeferredHolder;", false));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        work.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        work.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/neoforged/neoforge/fluids/FluidStack", "<init>", "(Lnet/minecraft/world/level/material/Fluid;I)V", false));
        work.instructions.add(new InsnNode(Opcodes.ICONST_0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/utils/FluidUtils", "insertForced", "(Lcom/hrznstudio/titanium/component/fluid/FluidTankComponent;Lnet/neoforged/neoforge/fluids/FluidStack;Z)I", false));
        work.instructions.add(new InsnNode(Opcodes.POP));
        work.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction"));
        work.instructions.add(new InsnNode(Opcodes.DUP));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new LdcInsnNode(0.2F));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "powerPerOperation", "I"));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction", "<init>", "(Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile;FI)V", false));
        work.instructions.add(new InsnNode(Opcodes.ARETURN));
        work.instructions.add(lNoWork);
        work.instructions.add(fNew(new Object[]{cn.name}, new Object[0]));
        work.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction"));
        work.instructions.add(new InsnNode(Opcodes.DUP));
        work.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        work.instructions.add(new InsnNode(Opcodes.FCONST_1));
        work.instructions.add(new InsnNode(Opcodes.ICONST_0));
        work.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction", "<init>", "(Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile;FI)V", false));
        work.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchPlantGathererTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode work = findMethod(cn, "work", "()Lcom/buuz135/industrial/block/tile/IndustrialWorkingTile$WorkAction;");
        if (work == null) fail("PlantGathererTile.work missing");
        // 1. Replace BlockUtils.getBlockPosInAABB(aabb).size() -> OalgoTitaniumAuditHelper.aabbVolume(aabb)
        boolean vol = false;
        for (AbstractInsnNode n : work.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/buuz135/industrial/utils/BlockUtils") && mi.name.equals("getBlockPosInAABB")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode m2 && m2.owner.equals("java/util/List") && m2.name.equals("size")) {
                    work.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "aabbVolume", "(Lnet/minecraft/world/phys/AABB;)I", false));
                    work.instructions.remove(nx);
                    vol = true;
                    break;
                }
            }
        }
        if (!vol) fail("PlantGathererTile.work getBlockPosInAABB().size() missing");

        // 2. Replace lambda$work$0 (Supplier<PlantRecollectable>) with zero-stream helper call
        MethodNode lam0 = findMethod(cn, "lambda$work$0", "(Lnet/minecraft/core/BlockPos;)Lcom/buuz135/industrial/api/plant/PlantRecollectable;");
        if (lam0 != null) {
            lam0.instructions.clear();
            lam0.tryCatchBlocks.clear();
            lam0.localVariables = null;
            lam0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            lam0.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            lam0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            lam0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            lam0.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            lam0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            lam0.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            lam0.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findRecollectable",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lcom/buuz135/industrial/api/plant/PlantRecollectable;", false));
            lam0.instructions.add(new InsnNode(Opcodes.ARETURN));
        }

        // 3. Replace IFRegistries.PLANT_RECOLLECTABLES_REGISTRY.stream()...findFirst() in work() with Optional.ofNullable(findRecollectable(...))
        boolean repReg = false;
        for (AbstractInsnNode n : work.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("com/buuz135/industrial/registry/IFRegistries") && fi.name.equals("PLANT_RECOLLECTABLES_REGISTRY")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("findFirst"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        work.instructions.remove(cur);
                        cur = nx;
                    }
                    // Determine local var index holding `BlockPos pointed` (in `work`, right before `getBlockState` inside the loop — it's slot 3)
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findRecollectable",
                            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lcom/buuz135/industrial/api/plant/PlantRecollectable;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    work.instructions.insertBefore(n, rep);
                    work.instructions.remove(n);
                    work.instructions.remove(end);
                    repReg = true;
                    break;
                }
            }
        }
        if (!repReg) fail("PlantGathererTile.work PLANT_RECOLLECTABLES_REGISTRY.stream() missing");

        addMarker(cn);
        return true;
    }

    static boolean patchHydroponicBedTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "findRecollectable",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        if (mn == null) fail("HydroponicBedTile.findRecollectable missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lEnd = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findRecollectable",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lcom/buuz135/industrial/api/plant/PlantRecollectable;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedRecollectable", "Lcom/buuz135/industrial/api/plant/PlantRecollectable;"));
        mn.instructions.add(lEnd);
        mn.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "com/buuz135/industrial/api/plant/PlantRecollectable"}, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchExplosionTickHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "serverTick", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Pre;)V");
        if (mn == null) fail("ExplosionTickHandler.serverTick missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String[] lists = {"removalProcessList", "processExplosionList"};
        String[] types = {"com/buuz135/industrial/utils/explosion/ExplosionHelper$RemovalProcess", "com/buuz135/industrial/utils/explosion/ProcessExplosion"};
        for (int k = 0; k < 2; k++) {
            LabelNode lSkip = new LabelNode(), lLoop = new LabelNode(), lUpd = new LabelNode(), lNext = new LabelNode();
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, lists[k], "Ljava/util/List;"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, lists[k], "Ljava/util/List;"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
            mn.instructions.add(new InsnNode(Opcodes.ISUB));
            mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            mn.instructions.add(lLoop);
            mn.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Pre", Opcodes.INTEGER}, new Object[0]));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new JumpInsnNode(Opcodes.IFLT, lSkip));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, lists[k], "Ljava/util/List;"));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, types[k]));
            mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, types[k], "isDead", "()Z", false));
            mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUpd));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, lists[k], "Ljava/util/List;"));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
            mn.instructions.add(new InsnNode(Opcodes.POP));
            mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lNext));
            mn.instructions.add(lUpd);
            mn.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Pre", Opcodes.INTEGER, types[k]}, new Object[0]));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, types[k], "updateProcess", "()V", false));
            mn.instructions.add(lNext);
            mn.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Pre", Opcodes.INTEGER, types[k]}, new Object[0]));
            mn.instructions.add(new IincInsnNode(1, -1));
            mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            mn.instructions.add(lSkip);
            mn.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Pre"}, new Object[0]));
        }
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchIFClientEvents(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "blockOverlayEvent", "(Lnet/neoforged/neoforge/client/event/ExtractBlockOutlineRenderStateEvent;)V");
        if (mn == null) fail("IFClientEvents.blockOverlayEvent missing");
        // Verify it truly discards outlines via a dead lambda returning false!
        MethodNode lam = findMethod(cn, "lambda$blockOverlayEvent$0", null);
        if (lam == null) fail("IFClientEvents.lambda$blockOverlayEvent$0 missing");
        boolean onlyReturnsFalse = countOpcode(lam, Opcodes.ICONST_0) == 1 && countOpcode(lam, Opcodes.IRETURN) == 1 && lam.instructions.size() <= 10;
        if (!onlyReturnsFalse) fail("IFClientEvents.lambda$blockOverlayEvent$0 is no longer a dead false-stub!");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchConnectedDrawers(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. In rebuild(): reject StorageControllerTile in loop 1 (prevents 20Hz infinite rebuild!)
        MethodNode rb = findMethod(cn, "rebuild", "()V");
        if (rb == null) fail("ConnectedDrawers.rebuild missing");
        boolean rejected = false;
        for (AbstractInsnNode n : rb.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ti.desc.equals("com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile")) {
                // Insert: `DUP; INSTANCEOF StorageControllerTile; IFNE <skipToNotInstance>` — wait, easier: use static helper `isValidConnectedDrawer(BlockEntity)`!
                rb.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidConnectedItemDrawer",
                        "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Z", false));
                rejected = true;
                break;
            }
        }
        if (!rejected) fail("ConnectedDrawers.rebuild ItemControllableDrawerTile INSTANCEOF missing");

        // 2. Replace rebuildShapes() stream().map().toList() with buildDrawerShapes(this.connectedDrawers)
        MethodNode rs = findMethod(cn, "rebuildShapes", "()V");
        if (rs == null) fail("ConnectedDrawers.rebuildShapes missing");
        boolean rep = false;
        for (AbstractInsnNode n : rs.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        rs.instructions.remove(cur);
                        cur = nx;
                    }
                    rs.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "buildDrawerShapes", "(Ljava/util/List;)Ljava/util/List;", false));
                    rs.instructions.remove(end);
                    rep = true;
                    break;
                }
            }
        }
        if (!rep) fail("ConnectedDrawers.rebuildShapes stream() missing");

        addMarker(cn);
        return true;
    }

    static void addIsValidConnectedItemDrawerHelper(ClassNode helperCn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isValidConnectedItemDrawer",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/buuz135/functionalstorage/block/tile/StorageControllerTile"));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile"));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lFalse);
        m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/block/entity/BlockEntity"}, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        helperCn.methods.add(m);
    }

    static boolean patchChorusCache(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
        if (init == null) fail("ChorusCache.<init> missing");
        // Replace <init> with O(N) HashSet visited + world.isLoaded(blockPos) guard!
        init.instructions.clear();
        init.tryCatchBlocks.clear();
        init.localVariables = null;
        LabelNode lWhile = new LabelNode(), lDone = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "world", "Lnet/minecraft/world/level/Level;"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        init.instructions.add(new InsnNode(Opcodes.DUP));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "chorus", "Ljava/util/List;"));
        init.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayDeque"));
        init.instructions.add(new InsnNode(Opcodes.DUP));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        init.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        init.instructions.add(new InsnNode(Opcodes.DUP));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "push", "(Ljava/lang/Object;)V", false));
        Object[] wLoc = new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/util/ArrayDeque", "java/util/HashSet"};
        init.instructions.add(lWhile);
        init.instructions.add(fNew(wLoc, new Object[0]));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "isEmpty", "()Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "pop", "()Ljava/lang/Object;", false));
        init.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lWhile));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/utils/BlockUtils", "isChorus", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lWhile));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        init.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        init.instructions.add(new InsnNode(Opcodes.ICONST_0));
        init.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "offset", "(III)Lnet/minecraft/core/BlockPos;", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        init.instructions.add(new InsnNode(Opcodes.ICONST_1));
        init.instructions.add(new InsnNode(Opcodes.ICONST_1));
        init.instructions.add(new InsnNode(Opcodes.ICONST_1));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "offset", "(III)Lnet/minecraft/core/BlockPos;", false));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;", false));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        Object[] lLoc = new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/util/ArrayDeque", "java/util/HashSet", "net/minecraft/core/BlockPos", "java/util/Iterator"};
        init.instructions.add(lLoop);
        init.instructions.add(fNew(lLoc, new Object[0]));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        init.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lWhile));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        init.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        init.instructions.add(new LdcInsnNode(1024.0D));
        init.instructions.add(new InsnNode(Opcodes.DCMPL));
        init.instructions.add(new JumpInsnNode(Opcodes.IFGT, lLoop));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "contains", "(Ljava/lang/Object;)Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/utils/BlockUtils", "isChorus", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        init.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        init.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        init.instructions.add(new InsnNode(Opcodes.POP));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "push", "(Ljava/lang/Object;)V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chorus", "Ljava/util/List;"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        init.instructions.add(new InsnNode(Opcodes.POP));
        init.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        init.instructions.add(lDone);
        init.instructions.add(fNew(wLoc, new Object[0]));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchTreeCache(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. Primitive comparator math in lambda$new$0 / lambda$new$1 (zero Vec3i alloc per heap sift!)
        MethodNode l0 = findMethod(cn, "lambda$new$0", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)D");
        if (l0 != null) {
            l0.instructions.clear();
            l0.tryCatchBlocks.clear();
            l0.localVariables = null;
            l0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            l0.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            l0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            l0.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            l0.instructions.add(new InsnNode(Opcodes.ISUB));
            l0.instructions.add(new InsnNode(Opcodes.I2D));
            l0.instructions.add(new InsnNode(Opcodes.DUP2));
            l0.instructions.add(new InsnNode(Opcodes.DMUL));
            l0.instructions.add(new InsnNode(Opcodes.DRETURN));
        }
        MethodNode l1 = findMethod(cn, "lambda$new$1", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)D");
        if (l1 != null) {
            l1.instructions.clear();
            l1.tryCatchBlocks.clear();
            l1.localVariables = null;
            // dx^2 + dz^2 (same as value.distSqr(new Vec3i(current.getX(), value.getY(), current.getZ())))
            l1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            l1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            l1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            l1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            l1.instructions.add(new InsnNode(Opcodes.ISUB));
            l1.instructions.add(new InsnNode(Opcodes.I2D));
            l1.instructions.add(new InsnNode(Opcodes.DUP2));
            l1.instructions.add(new InsnNode(Opcodes.DMUL));
            l1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            l1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            l1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            l1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            l1.instructions.add(new InsnNode(Opcodes.ISUB));
            l1.instructions.add(new InsnNode(Opcodes.I2D));
            l1.instructions.add(new InsnNode(Opcodes.DUP2));
            l1.instructions.add(new InsnNode(Opcodes.DMUL));
            l1.instructions.add(new InsnNode(Opcodes.DADD));
            l1.instructions.add(new InsnNode(Opcodes.DRETURN));
        }

        // 2. Guard Level.getBlockState(pos) in scanForTreeBlockSection() with isLoaded(pos) via safeGetBlockStateOrAir helper
        MethodNode scan = findMethod(cn, "scanForTreeBlockSection", "()V");
        if (scan == null) fail("TreeCache.scanForTreeBlockSection missing");
        int gs = 0;
        for (AbstractInsnNode n : scan.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockState")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")) {
                scan.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlockStateIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                gs++;
            }
        }
        if (gs < 2) fail("TreeCache.scanForTreeBlockSection expected >=2 getBlockState calls, got " + gs);
        addMarker(cn);
        return true;
    }

    static void addGetBlockStateIfLoadedHelper(ClassNode helperCn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBlockStateIfLoaded",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
        LabelNode lUnloaded = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.add(lUnloaded);
        m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, new Object[0]));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        helperCn.methods.add(m);
    }

    static boolean patchBasicAddonContainer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "update", "()V");
        if (mn == null) fail("BasicAddonContainer.update missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        String SLOT = "com/hrznstudio/titanium/container/addon/UpdatableSlotItemHandler";
        Object[] loc = new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER};
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lnet/minecraft/core/NonNullList;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        mn.instructions.add(lLoop);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "update", "()V", false));
        mn.instructions.add(lNext);
        mn.instructions.add(fNew(new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Object"}, new Object[0]));
        mn.instructions.add(new IincInsnNode(2, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lDone);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static byte[] buildFullHelper() {
        byte[] base = buildHelper();
        ClassNode cn = new ClassNode();
        new ClassReader(base).accept(cn, ClassReader.EXPAND_FRAMES);
        addFirstStackHelpers(cn);
        addClampSlotHelper(cn);
        addIsValidConnectedItemDrawerHelper(cn);
        addGetBlockStateIfLoadedHelper(cn);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        boolean checkOnly = mode.equals("check");

        String[] classes = {
            "com/buuz135/functionalstorage/client/gui/ArmoryCabinetScreen.class",
            "com/hrznstudio/titanium/client/screen/container/BasicContainerScreen.class",
            "com/hrznstudio/titanium/client/screen/ScreenAddonScreen.class",
            "com/hrznstudio/titanium/client/screen/addon/FacingHandlerScreenAddon.class",
            "com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class",
            "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class",
            "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile.class",
            "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile$ClientScreen.class",
            "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile.class",
            "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile$ClientScreen.class",
            "com/buuz135/functionalstorage/util/CompactingUtil.class",
            "com/buuz135/industrial/block/transportstorage/conveyor/ConveyorSplittingUpgrade.class",
            "com/buuz135/industrial/block/transportstorage/transporter/TransporterItemType.class",
            "com/buuz135/industrial/block/transportstorage/transporter/TransporterFluidType.class",
            "com/buuz135/industrial/block/generator/tile/MycelialReactorTile.class",
            "com/buuz135/industrial/block/core/tile/DissolutionChamberTile.class",
            "com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile.class",
            "com/hrznstudio/titanium/compat/almostunified/AlmostUnifiedAdapter$Adapter.class",
            "com/buuz135/industrial/block/agriculturehusbandry/tile/MobCrusherTile.class",
            "com/buuz135/industrial/block/agriculturehusbandry/tile/SlaughterFactoryTile.class",
            "com/buuz135/industrial/block/agriculturehusbandry/tile/PlantGathererTile.class",
            "com/buuz135/industrial/block/agriculturehusbandry/tile/HydroponicBedTile.class",
            "com/buuz135/industrial/utils/explosion/ExplosionTickHandler.class",
            "com/buuz135/industrial/proxy/client/event/IFClientEvents.class",
            "com/buuz135/functionalstorage/util/ConnectedDrawers.class",
            "com/buuz135/industrial/utils/apihandlers/plant/ChorusCache.class",
            "com/buuz135/industrial/utils/apihandlers/plant/TreeCache.class",
            "com/hrznstudio/titanium/container/BasicAddonContainer.class",
        };

        int pending = 0, already = 0;
        if (!checkOnly) {
            Path hp = outDir.resolve(HELPER + ".class");
            Files.createDirectories(hp.getParent());
            Files.write(hp, buildFullHelper());
        } else {
            if (!Files.exists(inDir.resolve(HELPER + ".class"))) pending++;
            else already++;
        }

        for (String rel : classes) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) fail("Missing class " + rel);
            ClassNode cn = readClass(p);
            if (hasMarker(cn)) {
                boolean abiFixed = fixStaleAbi(cn);
                if (abiFixed) {
                    pending++;
                    if (!checkOnly) {
                        byte[] bytes = writeAndVerify(cn);
                        Path out = outDir.resolve(rel);
                        Files.createDirectories(out.getParent());
                        Files.write(out, bytes);
                    }
                } else {
                    already++;
                }
                continue;
            }
            boolean changed = switch (rel) {
                case "com/buuz135/functionalstorage/client/gui/ArmoryCabinetScreen.class" -> patchArmoryCabinetScreen(cn);
                case "com/hrznstudio/titanium/client/screen/container/BasicContainerScreen.class" -> patchBasicContainerScreen(cn);
                case "com/hrznstudio/titanium/client/screen/ScreenAddonScreen.class" -> patchScreenAddonScreen(cn);
                case "com/hrznstudio/titanium/client/screen/addon/FacingHandlerScreenAddon.class" -> patchFacingHandlerScreenAddon(cn);
                case "com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class" -> patchTankScreenAddonFixed(cn);
                case "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class" -> patchItemInfinityBackpack(cn);
                case "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile.class" -> patchOreLaserBaseTile(cn);
                case "com/buuz135/industrial/block/resourceproduction/tile/OreLaserBaseTile$ClientScreen.class" -> patchDepthInputLambda(cn, "OreLaserBaseTile$ClientScreen");
                case "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile.class" -> patchFluidLaserBaseTile(cn);
                case "com/buuz135/industrial/block/resourceproduction/tile/FluidLaserBaseTile$ClientScreen.class" -> patchDepthInputLambda(cn, "FluidLaserBaseTile$ClientScreen");
                case "com/buuz135/functionalstorage/util/CompactingUtil.class" -> patchCompactingUtil(cn);
                case "com/buuz135/industrial/block/transportstorage/conveyor/ConveyorSplittingUpgrade.class" -> patchConveyorSplittingUpgrade(cn);
                case "com/buuz135/industrial/block/transportstorage/transporter/TransporterItemType.class" -> patchTransporterItemType(cn);
                case "com/buuz135/industrial/block/transportstorage/transporter/TransporterFluidType.class" -> patchTransporterFluidType(cn);
                case "com/buuz135/industrial/block/generator/tile/MycelialReactorTile.class" -> patchMycelialReactorTile(cn);
                case "com/buuz135/industrial/block/core/tile/DissolutionChamberTile.class" -> patchDissolutionChamberTile(cn);
                case "com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile.class" -> patchItemControllableDrawerTile(cn);
                case "com/hrznstudio/titanium/compat/almostunified/AlmostUnifiedAdapter$Adapter.class" -> patchAlmostUnifiedAdapter(cn);
                case "com/buuz135/industrial/block/agriculturehusbandry/tile/MobCrusherTile.class" -> patchMobCrusherTile(cn);
                case "com/buuz135/industrial/block/agriculturehusbandry/tile/SlaughterFactoryTile.class" -> patchSlaughterFactoryTile(cn);
                case "com/buuz135/industrial/block/agriculturehusbandry/tile/PlantGathererTile.class" -> patchPlantGathererTile(cn);
                case "com/buuz135/industrial/block/agriculturehusbandry/tile/HydroponicBedTile.class" -> patchHydroponicBedTile(cn);
                case "com/buuz135/industrial/utils/explosion/ExplosionTickHandler.class" -> patchExplosionTickHandler(cn);
                case "com/buuz135/industrial/proxy/client/event/IFClientEvents.class" -> patchIFClientEvents(cn);
                case "com/buuz135/functionalstorage/util/ConnectedDrawers.class" -> patchConnectedDrawers(cn);
                case "com/buuz135/industrial/utils/apihandlers/plant/ChorusCache.class" -> patchChorusCache(cn);
                case "com/buuz135/industrial/utils/apihandlers/plant/TreeCache.class" -> patchTreeCache(cn);
                case "com/hrznstudio/titanium/container/BasicAddonContainer.class" -> patchBasicAddonContainer(cn);
                default -> false;
            };
            if (changed) {
                pending++;
                if (!checkOnly) {
                    byte[] bytes = writeAndVerify(cn);
                    Path out = outDir.resolve(rel);
                    Files.createDirectories(out.getParent());
                    Files.write(out, bytes);
                }
            }
        }
        System.out.println("SUMMARY pending=" + pending + " already=" + already);
    }

    static boolean fixStaleAbi(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi) {
                    if (mi.owner.equals("com/hrznstudio/titanium/component/bundle/LockableInventoryBundle")
                            && mi.name.equals("getInventory")
                            && mi.desc.equals("()Lcom/hrznstudio/titanium/component/inventory/SidedInventoryComponent;")) {
                        mi.desc = "()Lcom/hrznstudio/titanium/component/inventory/InventoryComponent;";
                        changed = true;
                    } else if (mi.owner.equals("com/hrznstudio/titanium/module/deferred/fluid/DeferredFluid")
                            && mi.name.equals("getSourceFluid")) {
                        mi.owner = "com/hrznstudio/titanium/fluid/TitaniumFluidInstance";
                        changed = true;
                    } else if (mi.owner.equals("com/buuz135/industrial/utils/FluidUtils")
                            && mi.name.equals("insertForced")
                            && mi.desc.equals("(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/neoforged/neoforge/fluids/FluidStack;Z)I")) {
                        mi.desc = "(Lcom/hrznstudio/titanium/component/fluid/FluidTankComponent;Lnet/neoforged/neoforge/fluids/FluidStack;Z)I";
                        changed = true;
                    }
                } else if (n instanceof FieldInsnNode fi) {
                    if (fi.owner.equals("com/buuz135/industrial/module/ModuleCore")
                            && (fi.name.equals("MEAT") || fi.name.equals("PINK_SLIME"))
                            && fi.desc.equals("Lcom/hrznstudio/titanium/module/deferred/fluid/DeferredFluid;")) {
                        fi.desc = "Lcom/hrznstudio/titanium/fluid/TitaniumFluidInstance;";
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }
}
"""


def compile_and_run(mode: str, jar_path: Path, asm_dir: str | None = None) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_paths(asm_dir)
    asm_cp = os.pathsep.join(asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="tit_audit_") as td:
        tmp = Path(td)
        src = tmp / "PatchTitaniumAudit.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        model_pending = False
        model_bytes = None
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel in names:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))
            if HELPER_ENTRY in names:
                dest = in_dir / HELPER_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_ENTRY))
            if MODEL_ENTRY in names:
                data = json.loads(zf.read(MODEL_ENTRY).decode("utf-8-sig"))
                tex = data.setdefault("textures", {})
                if tex.get("particle") != MODEL_PARTICLE:
                    tex["particle"] = MODEL_PARTICLE
                    model_pending = True
                    model_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")

        rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")

        run = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchTitaniumAudit", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        out_text = (run.stdout + run.stderr).strip()
        replacements: dict[str, bytes] = {}
        if run.returncode == 0 and mode == "apply":
            for f in sorted(out_dir.rglob("*.class")):
                rel = f.relative_to(out_dir).as_posix()
                replacements[rel] = f.read_bytes()
            if model_pending and model_bytes is not None:
                replacements[MODEL_ENTRY] = model_bytes
        if mode == "check" and model_pending:
            out_text += f"\nMODEL_PENDING={MODEL_ENTRY}"
            return (1 if run.returncode == 0 else run.returncode), out_text, replacements
        return run.returncode, out_text, replacements


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename) or zi.filename in seen:
                    continue
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                write_zip_entry(zout, zi, zin.read(zi.filename) if data is None else data)
            for name, data in sorted(replacements.items()):
                if name not in seen:
                    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[int, str]:
    rc, msg, _ = compile_and_run("check", jar_path, asm_dir)
    if rc != 0:
        return rc, msg
    if "pending=0 " in msg:
        return 0, f"PATCHED {msg}"
    return 1, f"UNPATCHED {msg}"


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[int, str]:
    rc_chk, msg_chk = check_jar(jar_path, asm_dir)
    if rc_chk == 0:
        return 0, f"ALREADY_PATCHED {msg_chk}"
    if rc_chk != 1:
        return rc_chk, msg_chk
    rc, msg, reps = compile_and_run("apply", jar_path, asm_dir)
    if rc != 0:
        return rc, msg
    rewrite_jar(jar_path, reps)
    return 0, f"PATCHED changed={len(reps)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="tit_selftest_") as td:
        tmp = Path(td)
        work = tmp / "work.jar"
        work2 = tmp / "work2.jar"
        shutil.copy2(jar_path, work)
        shutil.copy2(jar_path, work2)

        r1, m1 = apply_jar(work, asm_dir)
        chk, mchk = check_jar(work, asm_dir)
        h1 = sha256_file(work)

        r2, m2 = apply_jar(work, asm_dir)
        h2 = sha256_file(work)
        idem = (r2 == 0 and h1 == h2)

        r3, _ = apply_jar(work2, asm_dir)
        h3 = sha256_file(work2)
        det = (r3 == 0 and h1 == h3)

        # Negative test: corrupt class bytes in a temp copy -> expect nonzero exit
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for zi in zin.infolist():
                if zi.filename == TARGET_CLASSES[0]:
                    write_zip_entry(zout, zi, b"\xCA\xFE\xBA\xBE\x00\x00\x00\x41")
                else:
                    write_zip_entry(zout, zi, zin.read(zi.filename))
        try:
            neg_rc, _ = check_jar(neg_jar, asm_dir)
            neg_ok = neg_rc != 0
        except Exception:
            neg_ok = True

        with zipfile.ZipFile(work, "r") as zf:
            tz = zf.testzip()
            bad_jij = [zi.filename for zi in zf.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]

        javap = find_java_tool("javap")
        jp = subprocess.run([javap, "-cp", str(work), "-p", "-c", "-v", HELPER_ENTRY[:-6].replace("/", ".")] + [c[:-6].replace("/", ".") for c in TARGET_CLASSES], capture_output=True, text=True)
        javap_err = jp.stderr.count("Error:") + (1 if jp.returncode != 0 else 0)

        print(f"r1=({r1},{m1}) check=({chk},{mchk}) IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={len(bad_jij)} javap_err={javap_err}")
        ok = (r1 == 0 and chk == 0 and idem and det and neg_ok and tz is None and not bad_jij and javap_err == 0)
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)

    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        rc, msg = check_jar(jar, args.asm_dir)
        print(msg)
        return rc
    if args.apply:
        rc, msg = apply_jar(jar, args.asm_dir)
        print(msg)
        return rc
    ap.error("Specify --check, --apply, or --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
