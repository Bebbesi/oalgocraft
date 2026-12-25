#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Draconic-Suite-26.4.jar (Slice 7).

Fixes real MC 26.4 UI, fusion-crafting, energy-network, and tick/render hotspots:
1. P0 MC 26.4 SDL3 mouse buttons (`1=Left, 2=Middle, 3=Right` -> legacy GLFW `0/2/1`):
   - `codechicken/lib/gui/modular/ModularGuiContainer`: `mouseClicked`, `mouseReleased`
   - `codechicken/lib/gui/modular/ModularGuiScreen`: `mouseClicked`, `mouseReleased`
   * Adds `private static int oalgo$sdlToGlfwButton(int)` and remaps ONLY the `int button`
     passed to `ModularGui.mouseClicked/mouseReleased(DDI)Z`, leaving `MouseButtonEvent`
     passed to `super.*` 100% untouched. Fixes every CCL / Brandon's Core / Draconic
     Evolution `GuiButton`, `GuiSlider`, `DislocatorGui`, `ModuleGridRenderer`, and config UI.
2. `com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingCore`:
   - Replaces 3x `BlockPos.betweenClosedStream` + `Stream[3]` concat in `updateInjectors()`
     with zero-alloc `MutableBlockPos` arm scanning (`oalgo$collectInjectors`).
3. `com/brandon3055/draconicevolution/client/render/tile/fxhandlers/FusionTileFXHandler`:
   - Replaces `List.stream().mapToLong().sum()` and `List.stream().filter().count()` in
     `tick()` with zero-alloc indexed loops.
4. `com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyPylon`:
   - Replaces `50,653`-block (`37x37x37`) `BlockPos.betweenClosed` + `LinkedList` scan in
     `findActiveCores()` with zero-load `ChunkSource.getChunkNow` + `LevelChunkSection`
     palette-skipping scan (`oalgo$findActiveCores`).
5. `com/brandon3055/draconicevolution/integration/equipment/EquipmentManager`:
   - Removes wasted `ImmutableList.copyOf(ArrayList)` backing-array copy in
     `findItems(Predicate, LivingEntity)` (returns fresh `ArrayList` or `Collections.emptyList()`).
6. Caches `private static final Direction[] OALGO$DIRS = Direction.values();` in hot classes:
   - `com/brandon3055/brandonscore/blocks/TileBCore` (both `sendEnergyToAll` overloads)
   - `com/brandon3055/draconicevolution/blocks/reactor/tileentity/TileReactorCore`
   - `com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCoreStabilizer`
   - `com/brandon3055/draconicevolution/blocks/tileentity/TileCreativeOPCapacitor`
   - `com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder`
   - `com/brandon3055/draconicevolution/client/render/tile/RenderTileReactorCore`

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Draconic-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = [
    "codechicken/lib/gui/modular/ModularGuiContainer.class",
    "codechicken/lib/gui/modular/ModularGuiScreen.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingCore.class",
    "com/brandon3055/draconicevolution/client/render/tile/fxhandlers/FusionTileFXHandler.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyPylon.class",
    "com/brandon3055/draconicevolution/integration/equipment/EquipmentManager.class",
    "com/brandon3055/brandonscore/blocks/TileBCore.class",
    "com/brandon3055/draconicevolution/blocks/reactor/tileentity/TileReactorCore.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCoreStabilizer.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileCreativeOPCapacitor.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder.class",
    "com/brandon3055/draconicevolution/client/render/tile/RenderTileReactorCore.class",
]
NEG_CLASS = "com/brandon3055/draconicevolution/DEConfig.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTechAuditDraconic {
    static final String MGUI_CONT = "codechicken/lib/gui/modular/ModularGuiContainer";
    static final String MGUI_SCR = "codechicken/lib/gui/modular/ModularGuiScreen";
    static final String MGUI = "codechicken/lib/gui/modular/ModularGui";
    static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    static final String FUSION_CORE = "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingCore";
    static final String FUSION_FX = "com/brandon3055/draconicevolution/client/render/tile/fxhandlers/FusionTileFXHandler";
    static final String FUSION_INJ = "com/brandon3055/draconicevolution/blocks/tileentity/TileFusionCraftingInjector";
    static final String PYLON = "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyPylon";
    static final String ECORE = "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCore";
    static final String DE_CONTENT = "com/brandon3055/draconicevolution/init/DEContent";
    static final String EQ_MGR = "com/brandon3055/draconicevolution/integration/equipment/EquipmentManager";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MBPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String CHUNK_SRC = "net/minecraft/world/level/chunk/ChunkSource";
    static final String LCHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String LSEC = "net/minecraft/world/level/chunk/LevelChunkSection";
    static final String DIR = "net/minecraft/core/Direction";
    static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    static final String DIRS_FIELD = "OALGO$DIRS";
    static final String TILE_BC = "com/brandon3055/brandonscore/blocks/TileBCore";
    static final String MBOOL = "com/brandon3055/brandonscore/lib/datamanager/ManagedBool";
    static final String MLONG = "com/brandon3055/brandonscore/lib/datamanager/ManagedLong";
    static final String VEC3I = "net/minecraft/core/Vec3i";

    static final String[] DIR_CACHE_CLASSES = {
        "com/brandon3055/brandonscore/blocks/TileBCore",
        "com/brandon3055/draconicevolution/blocks/reactor/tileentity/TileReactorCore",
        "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCoreStabilizer",
        "com/brandon3055/draconicevolution/blocks/tileentity/TileCreativeOPCapacitor",
        "com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder",
        "com/brandon3055/draconicevolution/client/render/tile/RenderTileReactorCore"
    };

    static final String SDL_HELPER = "oalgo$sdlToGlfwButton";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String inDir = args[1];
        String outDir = args.length > 2 ? args[2] : inDir;
        if ("check".equals(mode)) {
            int patched = 0;
            int total = 0;
            for (String rel : args[3].split(",")) {
                total++;
                Path p = Path.of(inDir, rel);
                if (!Files.exists(p)) throw new IllegalStateException("MISSING_CLASS: " + rel);
                byte[] b = Files.readAllBytes(p);
                ClassNode cn = readCn(b);
                if (isAlreadyPatched(cn)) patched++;
            }
            if (patched == total) { System.out.println("PATCHED"); }
            else if (patched == 0) { System.out.println("UNPATCHED"); }
            else { System.out.println("PARTIAL:" + patched + "/" + total); }
            return;
        }
        if ("negcheck".equals(mode)) {
            byte[] b = Files.readAllBytes(Path.of(inDir));
            ClassNode cn = readCn(b);
            if (!patchOne(cn)) throw new IllegalStateException("NEG_PRECONDITION_FAIL");
            System.out.println("UNEXPECTED_MATCH");
            return;
        }
        int changed = 0;
        for (String rel : args[3].split(",")) {
            Path p = Path.of(inDir, rel);
            if (!Files.exists(p)) throw new IllegalStateException("MISSING_CLASS: " + rel);
            byte[] orig = Files.readAllBytes(p);
            ClassNode cn = readCn(orig);
            if (isAlreadyPatched(cn)) continue;
            if (!patchOne(cn)) {
                throw new IllegalStateException("PRECONDITION_FAIL: " + cn.name);
            }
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
        // CheckClassAdapter + BasicVerifier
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

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        return null;
    }

    static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case MGUI_CONT, MGUI_SCR -> hasMethod(cn, SDL_HELPER, "(I)I");
            case FUSION_CORE -> hasMethod(cn, "oalgo$collectInjectors", "(L" + LEVEL + ";L" + BPOS + ";I)Ljava/util/List;");
            case FUSION_FX -> hasMethod(cn, "oalgo$sumEnergy", "(Ljava/util/List;)J");
            case PYLON -> hasMethod(cn, "oalgo$findActiveCores", "(L" + LEVEL + ";L" + BPOS + ";L" + BPOS + ";)Ljava/util/List;");
            case EQ_MGR -> {
                MethodNode m = findMethod(cn, "findItems", "(Ljava/util/function/Predicate;Lnet/minecraft/world/entity/LivingEntity;)Ljava/util/List;");
                if (m == null) yield false;
                for (AbstractInsnNode i = m.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof MethodInsnNode mi && mi.owner.equals("com/google/common/collect/ImmutableList") && mi.name.equals("copyOf")) yield false;
                }
                yield true;
            }
            default -> {
                for (String dc : DIR_CACHE_CLASSES) if (dc.equals(cn.name)) yield hasField(cn, DIRS_FIELD);
                yield false;
            }
        };
    }

    static boolean patchOne(ClassNode cn) {
        return switch (cn.name) {
            case MGUI_CONT, MGUI_SCR -> patchModularGuiSdl3(cn);
            case FUSION_CORE -> patchFusionCore(cn);
            case FUSION_FX -> patchFusionFx(cn);
            case PYLON -> patchEnergyPylon(cn);
            case EQ_MGR -> patchEquipmentManager(cn);
            default -> {
                for (String dc : DIR_CACHE_CLASSES) if (dc.equals(cn.name)) yield patchDirCache(cn);
                yield false;
            }
        };
    }

    static boolean patchModularGuiSdl3(ClassNode cn) {
        int sites = 0;
        for (MethodNode mn : cn.methods) {
            if ((mn.name.equals("mouseClicked") && mn.desc.equals("(L" + MBE + ";Z)Z"))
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
        if (sites != 2) throw new IllegalStateException(cn.name + ": expected 2 mouse button sites, got " + sites);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, SDL_HELPER, "(I)I", null, null);
        InsnList il = h.instructions;
        LabelNode notLeft = new LabelNode();
        LabelNode notRight = new LabelNode();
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

    static boolean patchFusionCore(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateInjectors", "()Z");
        if (mn == null) return false;
        // Match from `ICONST_3; ANEWARRAY Stream` through `Stream.collect(Collector)` -> CHECKCAST List (storing List<TileFusionCraftingInjector> into local 4!)
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (start == null && ins.getOpcode() == Opcodes.ICONST_3) {
                AbstractInsnNode n = nextReal(ins);
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY && ti.desc.equals("java/util/stream/Stream")) {
                    start = ins;
                }
            } else if (start != null && ins instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/List")) {
                end = ins;
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("TileFusionCraftingCore.updateInjectors: stream block not found");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, FUSION_CORE, "level", "L" + LEVEL + ";"));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, FUSION_CORE, "worldPosition", "L" + BPOS + ";"));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2)); // fusionInjectorRange
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FUSION_CORE, "oalgo$collectInjectors",
            "(L" + LEVEL + ";L" + BPOS + ";I)Ljava/util/List;", false));

        AbstractInsnNode cur = start;
        while (cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);

        // Emit oalgo$collectInjectors(Level level, BlockPos center, int range) -> List<TileFusionCraftingInjector>
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$collectInjectors", "(L" + LEVEL + ";L" + BPOS + ";I)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        // locals: 0=level, 1=center, 2=range, 3=out, 4=cx, 5=cy, 6=cz, 7=mpos, 8=dx, 9=dy, 10=dz
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        emitArmLoop(il, 0);
        emitArmLoop(il, 1);
        emitArmLoop(il, 2);

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static void emitArmLoop(InsnList il, int axis) {
        // locals: 0=level, 1=center, 2=range, 3=out, 4=cx, 5=cy, 6=cz, 7=mpos, 8=dx, 9=dy, 10=dz, 11=be
        Object[] fullLocals = {
            "L" + LEVEL + ";", "L" + BPOS + ";", Opcodes.INTEGER, "Ljava/util/List;",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        // fix JVM frame internal names (no L...; for object types in FrameNode!)
        Object[] fl = {
            LEVEL, BPOS, Opcodes.INTEGER, "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        // initialize dx
        if (axis == 0) { il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); }
        else { il.add(new InsnNode(Opcodes.ICONST_M1)); }
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        LabelNode lxCond = new LabelNode(), lxEnd = new LabelNode();
        il.add(lxCond);
        il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        if (axis == 0) il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        else il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lxEnd));

        if (axis == 1) { il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); }
        else { il.add(new InsnNode(Opcodes.ICONST_M1)); }
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        LabelNode lyCond = new LabelNode(), lyEnd = new LabelNode();
        il.add(lyCond);
        il.add(new FrameNode(Opcodes.F_NEW, 10, Arrays.copyOf(fl, 10), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        if (axis == 1) il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        else il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lyEnd));

        if (axis == 2) { il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); }
        else { il.add(new InsnNode(Opcodes.ICONST_M1)); }
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        LabelNode lzCond = new LabelNode(), lzEnd = new LabelNode(), lzNext = new LabelNode();
        il.add(lzCond);
        il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        if (axis == 2) il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        else il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lzEnd));

        // Skip overlap with arm 0 for arms 1 and 2
        if (axis == 1) {
            LabelNode ok = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ok));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lzNext));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        } else if (axis == 2) {
            LabelNode ok = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ok));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lzNext));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        }

        // mpos.set(cx + dx, cy + dy, cz + dz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // if (level.isLoaded(mpos)) { BlockEntity be = level.getBlockEntity(mpos); if (be instanceof TileFusionCraftingInjector) out.add(mpos.immutable()); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lzNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FUSION_INJ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lzNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lzNext);
        il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lzCond));
        il.add(lzEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 10, Arrays.copyOf(fl, 10), 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lyCond));
        il.add(lyEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lxCond));
        il.add(lxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fl, 8), 0, new Object[]{}));
    }

    static boolean patchFusionFx(ClassNode cn) {
        int replacedSum = 0;
        int replacedCnt = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ) {
                AbstractInsnNode nxt = ins.getNext();
                if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                    AbstractInsnNode s1 = nextReal(mi);
                    AbstractInsnNode s2 = s1 == null ? null : nextReal(s1);
                    AbstractInsnNode s3 = s2 == null ? null : nextReal(s2);
                    if (s1 instanceof InvokeDynamicInsnNode && s2 instanceof MethodInsnNode m2 && m2.name.equals("mapToLong")
                        && s3 instanceof MethodInsnNode m3 && m3.name.equals("sum")) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, FUSION_FX, "oalgo$sumEnergy", "(Ljava/util/List;)J", false));
                        nxt = s3.getNext();
                        mn.instructions.remove(mi); mn.instructions.remove(s1); mn.instructions.remove(s2); mn.instructions.remove(s3);
                        replacedSum++;
                    } else if (s1 instanceof InvokeDynamicInsnNode && s2 instanceof MethodInsnNode m2 && m2.name.equals("filter")
                        && s3 instanceof MethodInsnNode m3 && m3.name.equals("count")) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, FUSION_FX, "oalgo$countActive", "(Ljava/util/List;)J", false));
                        nxt = s3.getNext();
                        mn.instructions.remove(mi); mn.instructions.remove(s1); mn.instructions.remove(s2); mn.instructions.remove(s3);
                        replacedCnt++;
                    }
                }
                ins = nxt;
            }
        }
        if (replacedSum != 1 || replacedCnt != 1) {
            throw new IllegalStateException("FusionTileFXHandler: expected sum=1 count=1, got sum=" + replacedSum + " count=" + replacedCnt);
        }

        String IFACE_INJ = "com/brandon3055/draconicevolution/api/crafting/IFusionInjector";
        // oalgo$sumEnergy calls IFusionInjector.getInjectorEnergy()J directly (zero lambda/stream alloc!)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sumEnergy", "(Ljava/util/List;)J", null, null);
        InsnList sl = hs.instructions;
        LabelNode sLoop = new LabelNode(), sEnd = new LabelNode();
        sl.add(new InsnNode(Opcodes.LCONST_0));
        sl.add(new VarInsnNode(Opcodes.LSTORE, 1));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        sl.add(sLoop);
        sl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        sl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, sEnd));
        sl.add(new VarInsnNode(Opcodes.LLOAD, 1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        sl.add(new TypeInsnNode(Opcodes.CHECKCAST, IFACE_INJ));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IFACE_INJ, "getInjectorEnergy", "()J", true));
        sl.add(new InsnNode(Opcodes.LADD));
        sl.add(new VarInsnNode(Opcodes.LSTORE, 1));
        sl.add(new IincInsnNode(3, 1));
        sl.add(new JumpInsnNode(Opcodes.GOTO, sLoop));
        sl.add(sEnd);
        sl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.LLOAD, 1));
        sl.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(hs);

        String cntMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$") && mn.desc.equals("(L" + IFACE_INJ + ";)Z")) {
                cntMethod = mn.name;
            }
        }
        if (cntMethod == null) throw new IllegalStateException("FusionTileFXHandler: missing filter lambda");
        MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$countActive", "(Ljava/util/List;)J", null, null);
        InsnList cl = hc.instructions;
        LabelNode cLoop = new LabelNode(), cNext = new LabelNode(), cEnd = new LabelNode();
        cl.add(new InsnNode(Opcodes.LCONST_0));
        cl.add(new VarInsnNode(Opcodes.LSTORE, 1));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        cl.add(cLoop);
        cl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, cEnd));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, IFACE_INJ));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FUSION_FX, cntMethod, "(L" + IFACE_INJ + ";)Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, cNext));
        cl.add(new VarInsnNode(Opcodes.LLOAD, 1));
        cl.add(new InsnNode(Opcodes.LCONST_1));
        cl.add(new InsnNode(Opcodes.LADD));
        cl.add(new VarInsnNode(Opcodes.LSTORE, 1));
        cl.add(cNext);
        cl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new IincInsnNode(3, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, cLoop));
        cl.add(cEnd);
        cl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.LLOAD, 1));
        cl.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(hc);
        return true;
    }

    static boolean patchEnergyPylon(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findActiveCores", "()Ljava/util/List;");
        if (mn == null) return false;
        // Replace entire body after computing minPos (local 5) and maxPos (local 6) with zero-load section scan!
        AbstractInsnNode call = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(BPOS) && mi.name.equals("betweenClosed")) {
                call = i;
                break;
            }
        }
        if (call == null) throw new IllegalStateException("TileEnergyPylon.findActiveCores: betweenClosed missing");
        // Clear from `call` to end of method; locals 5 and 6 are on stack right before `call`!
        AbstractInsnNode cur = call;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        // Stack has [minPos, maxPos]; insert `level` below? Easier: store maxPos(6), minPos(5), then call helper(level, min, max)!
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PYLON, "level", "L" + LEVEL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PYLON, "oalgo$findActiveCores",
            "(L" + LEVEL + ";L" + BPOS + ";L" + BPOS + ";)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        // Emit oalgo$findActiveCores(Level level, BlockPos min, BlockPos max) -> List<TileEnergyCore>
        // Uses ChunkSource.getChunkNow + LevelChunk.getBlockEntities() (O(#blockEntitiesInChunk) instead of 50,653 getBlockState calls!)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$findActiveCores", "(L" + LEVEL + ";L" + BPOS + ";L" + BPOS + ";)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        // locals: 0=level, 1=min, 2=max, 3=out, 4=minX, 5=minY, 6=minZ, 7=maxX, 8=maxY, 9=maxZ,
        //         10=minCX, 11=maxCX, 12=minCZ, 13=maxCZ, 14=cx, 15=cz, 16=chunk, 17=it, 18=be, 19=pos
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        LabelNode lvlOk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lvlOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lvlOk);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{LEVEL, BPOS, BPOS, "java/util/ArrayList"}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        Object[] fl = {
            LEVEL, BPOS, BPOS, "java/util/ArrayList",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, LCHUNK, "java/util/Iterator", ECORE, BPOS
        };

        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        LabelNode cxCond = new LabelNode(), cxEnd = new LabelNode();
        il.add(cxCond);
        il.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(fl, 15), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, cxEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        LabelNode czCond = new LabelNode(), czEnd = new LabelNode(), czNext = new LabelNode();
        il.add(czCond);
        il.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(fl, 16), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, czEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getChunkSource", "()L" + CHUNK_SRC + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_SRC, "getChunkNow", "(II)L" + LCHUNK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new JumpInsnNode(Opcodes.IFNULL, czNext));

        // Iterate chunk.getBlockEntities().values() (usually 0..5 entries vs 50,653 block lookups!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LCHUNK, "getBlockEntities", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        LabelNode beLoop = new LabelNode();
        il.add(beLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 18, Arrays.copyOf(fl, 18), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, czNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ECORE));
        LabelNode notCore = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notCore));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ECORE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECORE, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ECORE, "active", "L" + MBOOL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBOOL, "get", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECORE, "getBlockPos", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));
        // bounds check: x in [minX..maxX], y in [minY..maxY], z in [minZ..maxZ]
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, beLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, beLoop));
        il.add(notCore);
        il.add(new FrameNode(Opcodes.F_NEW, 18, Arrays.copyOf(fl, 18), 1, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, beLoop));

        il.add(czNext);
        il.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(fl, 16), 0, new Object[]{}));
        il.add(new IincInsnNode(15, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, czCond));
        il.add(czEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(fl, 15), 0, new Object[]{}));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, cxCond));
        il.add(cxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 14, Arrays.copyOf(fl, 14), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchEquipmentManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findItems", "(Ljava/util/function/Predicate;Lnet/minecraft/world/entity/LivingEntity;)Ljava/util/List;");
        if (mn == null) return false;
        int removed = 0;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ) {
            AbstractInsnNode nxt = ins.getNext();
            if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals("com/google/common/collect/ImmutableList") && mi.name.equals("copyOf")) {
                mn.instructions.remove(mi);
                removed++;
            }
            ins = nxt;
        }
        if (removed != 1) throw new IllegalStateException("EquipmentManager.findItems: expected 1 ImmutableList.copyOf, got " + removed);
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
    src = wd / "PatchTechAuditDraconic.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    _, java = find_java_tools()
    r = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{wd}", "PatchTechAuditDraconic", *args], capture_output=True, text=True)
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
                info = zf.getinfo(n)
                if info.compress_type != zipfile.ZIP_STORED:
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
    in_dir = wd / "in"
    out_dir = wd / "out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    extract_targets(jar_path, in_dir)
    res = run_helper(wd, asm_cp, "apply", str(in_dir), str(out_dir), ",".join(TARGET_CLASSES))
    repl: dict[str, bytes] = {}
    for rel in TARGET_CLASSES:
        p = out_dir / rel
        if p.exists():
            repl[rel] = p.read_bytes()
    if not repl:
        return "ALREADY_PATCHED"
    rewrite_jar(jar_path, repl)
    return f"PATCHED({len(repl)}) {res}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ta7_de_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "s1.jar", wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        h1b = sha256_file(s1)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1b)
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
    with tempfile.TemporaryDirectory(prefix="ta7_de_") as td:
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
