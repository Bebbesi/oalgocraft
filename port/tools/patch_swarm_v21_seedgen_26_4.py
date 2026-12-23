#!/usr/bin/env python3
"""Deterministic MC 26.3 -> MC 26.4 (NeoForge 26.4 + DH 3.4.1 Vulkan) port patcher
for Distant Horizons SeedGen 0.9.1.

Ports Distant Horizons SeedGen 0.9.1 (26.3 NeoForge) cleanly to MC 26.4 + NeoForge
26.4.0.32-beta + DistantHorizons 3.4.1 (RenderPearl Vulkan):
  1. Remaps moved/renamed MC 26.4 types across all classes:
       - net/minecraft/world/level/NoiseColumn
           -> net/minecraft/world/level/levelgen/NoiseColumn
       - net/minecraft/world/level/levelgen/densityfunction/op/InterpolatedFunction
           -> net/minecraft/world/level/levelgen/densityfunction/op/upscale/UpscaleFunction
       - net/minecraft/world/level/biome/BiomeResolver
           -> net/minecraft/world/level/biome/NoiseBiomeResolver
       - net/minecraft/client/gui/components/CycleButton$OnValueChange
           -> net/minecraft/client/gui/components/AbstractCycleButton$OnValueChange
  2. Rewrites changed MC 26.4 / NeoForge 26.4 API callsites:
       - UpscaleFunction.cellSizeXz()/cellSizeY() -> .x().cellSize() / .y().cellSize()
       - WorldGenLevel.getUncachedNoiseBiome -> getBiome
       - ChunkGenerator.getBaseHeight -> getFirstFreeHeight
       - RandomState.create -> createForTesting
       - RandomState.surfaceSystem -> materialSystem
       - Structure.generate(14 args) & StructureStart.isValid() -> OalgoSeedGenCompat
       - RegistryOps.create(DynamicOps, HolderLookup$Provider) -> HolderGetter$Provider
       - Mth.clamp(III)I -> OalgoSeedGenCompat.clamp(III)I
       - Commands.LEVEL_GAMEMASTERS -> Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER))
         (MC 26.4 PermissionProviderCheck required by SuggestionBox.fromFullTree)
       - Brigadier IntegerArgumentType/LongArgumentType -> MC 26.4 SerializableArgument
         IntegerArgument/LongArgument (prevents SuggestionBox UnsupportedOperationException)
       - DataPackRegistriesHooks.getDataPackRegistries() -> getWorldRegistriesWithDimensions().toList()
       - SeedGenConfigScreen: CycleButton$Builder.withValues return type (AbstractCycleButton$Builder),
         lambda$init$0..7 param 1 (AbstractCycleButton), and Screen.extractRenderState(GuiGraphicsExtractor)
  3. Vulkan RenderPearl & DH 3.4.1 compatibility:
       - Strips the 6 OpenGL-only ExtendedLod* mixins from seedrenderer.dh.mixins.json
         and no-ops ExtendedLod.beginTerrainPass(int) / beforeDraw(ScaledLodBuffer) so
         missing org.lwjgl.opengl.GL20 can never throw NoClassDefFoundError on Vulkan.
       - Updates WorldGeneratorInjectorAccessor.seedgen$generatorsByLevel() and its
         callers (SeedWorldGenBinding.standDownFromLevel, WorldUnloadCleanup.dropGeneratorBindings)
         from java/util/HashMap -> java/util/concurrent/ConcurrentHashMap to match DH 3.4.1's
         WorldGeneratorInjector.worldGeneratorByLevelWrapper field (fixes InvalidAccessorException
         & shutdown watchdog deadlock).
       - Removes removed LevelReader.getBiomeManager() probe from TreeGrower$StandIn.recognise
         (prevents NoSuchMethodError during SeedWorldGenerator.createOrNull).
  4. AccessTransformer parity:
       - Adds `public net.minecraft.world.level.chunk.ChunkGenerator featuresPerStep`
         to META-INF/accesstransformer.cfg (matching seedrenderer.accesswidener).

Zero mixins added; uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

MIXIN_JSON = "seedrenderer.dh.mixins.json"
AT_CFG = "META-INF/accesstransformer.cfg"
AT_LINE = "public net.minecraft.world.level.chunk.ChunkGenerator featuresPerStep"
COMPAT_CLASS = "mobius/seedrenderer/compat/OalgoSeedGenCompat.class"
MARKER_CLASS = "mobius/seedrenderer/neoforge/SeedGenNeoForge.class"

OPENGL_EXTENDED_MIXINS = {
    "ExtendedLodBindMixin",
    "ExtendedLodBufferMixin",
    "ExtendedLodMeshMixin",
    "ExtendedLodProgramMixin",
    "ExtendedLodShaderMixin",
    "ExtendedLodTreeMixin",
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.MultiANewArrayInsnNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SeedGenPortPatcher implements Opcodes {
    private static final String COMPAT = "mobius/seedrenderer/compat/OalgoSeedGenCompat";
    private static final String UPSCALE = "net/minecraft/world/level/levelgen/densityfunction/op/upscale/UpscaleFunction";
    private static final String UPSCALE_AXIS = UPSCALE + "$Axis";
    private static final String CYCLE_BTN = "net/minecraft/client/gui/components/CycleButton";
    private static final String ABS_CYCLE_BTN = "net/minecraft/client/gui/components/AbstractCycleButton";
    private static final String CYCLE_BUILDER = CYCLE_BTN + "$Builder";
    private static final String ABS_CYCLE_BUILDER = ABS_CYCLE_BTN + "$Builder";
    private static final String CONFIG_SCREEN = "mobius/seedrenderer/config/SeedGenConfigScreen";
    private static final String CMD_CLASS = "mobius/seedrenderer/command/SeedRendererCommand";
    private static final String NF_PLATFORM = "mobius/seedrenderer/neoforge/NeoForgePlatform";
    private static final String EXT_LOD = "mobius/seedrenderer/dh/ExtendedLod";
    private static final String TREE_STANDIN = "mobius/seedrenderer/dh/TreeGrower$StandIn";
    private static final String WG_INJ_ACC = "mobius/seedrenderer/mixin/dh/WorldGeneratorInjectorAccessor";
    private static final String WG_BINDING = "mobius/seedrenderer/dh/SeedWorldGenBinding";
    private static final String WG_CLEANUP = "mobius/seedrenderer/dh/WorldUnloadCleanup";

    private static final Map<String, String> TYPE_MAP = new LinkedHashMap<>();
    static {
        TYPE_MAP.put(
                "net/minecraft/world/level/NoiseColumn",
                "net/minecraft/world/level/levelgen/NoiseColumn");
        TYPE_MAP.put(
                "net/minecraft/world/level/levelgen/densityfunction/op/InterpolatedFunction",
                UPSCALE);
        TYPE_MAP.put(
                "net/minecraft/world/level/biome/BiomeResolver",
                "net/minecraft/world/level/biome/NoiseBiomeResolver");
        TYPE_MAP.put(
                CYCLE_BTN + "$OnValueChange",
                ABS_CYCLE_BTN + "$OnValueChange");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SeedGenPortPatcher <check|apply> <dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        int changed = processAll(dir, apply);
        if (!apply) {
            System.exit(changed > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED_CLASSES=" + changed);
    }

    private static String mapInternal(String name) {
        if (name == null) {
            return null;
        }
        if (name.startsWith("[")) {
            return mapDesc(name);
        }
        String mapped = TYPE_MAP.get(name);
        return mapped != null ? mapped : name;
    }

    private static String mapDesc(String desc) {
        if (desc == null) {
            return null;
        }
        String out = desc;
        for (Map.Entry<String, String> e : TYPE_MAP.entrySet()) {
            out = out.replace("L" + e.getKey() + ";", "L" + e.getValue() + ";");
        }
        return out;
    }

    private static String mapSig(String sig) {
        if (sig == null) {
            return null;
        }
        String out = sig;
        for (Map.Entry<String, String> e : TYPE_MAP.entrySet()) {
            out = out.replace("L" + e.getKey() + ";", "L" + e.getValue() + ";");
            out = out.replace("L" + e.getKey() + "<", "L" + e.getValue() + "<");
        }
        return out;
    }

    private static Object mapBsmArg(Object arg) {
        if (arg instanceof Type t) {
            String d = t.getDescriptor();
            String md = mapDesc(d);
            return d.equals(md) ? arg : Type.getType(md);
        }
        if (arg instanceof Handle h) {
            String mo = mapInternal(h.getOwner());
            String md = mapDesc(h.getDesc());
            if (mo.equals(h.getOwner()) && md.equals(h.getDesc())) {
                return arg;
            }
            return new Handle(h.getTag(), mo, h.getName(), md, h.isInterface());
        }
        return arg;
    }

    private static boolean remapFrames(List<Object> list) {
        if (list == null) {
            return false;
        }
        boolean dirty = false;
        for (int i = 0; i < list.size(); i++) {
            Object o = list.get(i);
            if (o instanceof String s) {
                String ms = mapInternal(s);
                if (!s.equals(ms)) {
                    list.set(i, ms);
                    dirty = true;
                }
            }
        }
        return dirty;
    }

    private static int processAll(Path dir, boolean apply) throws IOException {
        List<Path> classFiles = new ArrayList<>();
        try (var stream = Files.walk(dir)) {
            stream.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".class"))
                    .sorted()
                    .forEach(classFiles::add);
        }
        int dirtyCount = 0;
        Path compatPath = dir.resolve(COMPAT + ".class");
        boolean compatExists = Files.isRegularFile(compatPath);
        if (!compatExists) {
            dirtyCount++;
            if (apply) {
                writeClass(compatPath, buildCompatClass());
            }
        }

        for (Path p : classFiles) {
            if (p.equals(compatPath)) {
                continue;
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            if (transformClass(cn)) {
                dirtyCount++;
                if (apply) {
                    writeClass(p, cn);
                }
            }
        }
        return dirtyCount;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
    }

    private static boolean transformClass(ClassNode cn) {
        boolean dirty = false;

        // 1. Generic type remapping across fields, methods, signatures, instructions, frames
        String newSuper = mapInternal(cn.superName);
        if (newSuper != null && !newSuper.equals(cn.superName)) {
            cn.superName = newSuper;
            dirty = true;
        }
        String newClsSig = mapSig(cn.signature);
        if (newClsSig != null && !newClsSig.equals(cn.signature)) {
            cn.signature = newClsSig;
            dirty = true;
        }
        for (int i = 0; i < cn.interfaces.size(); i++) {
            String itf = cn.interfaces.get(i);
            String mitf = mapInternal(itf);
            if (!itf.equals(mitf)) {
                cn.interfaces.set(i, mitf);
                dirty = true;
            }
        }
        for (FieldNode fn : cn.fields) {
            String md = mapDesc(fn.desc);
            if (!fn.desc.equals(md)) {
                fn.desc = md;
                dirty = true;
            }
            String ms = mapSig(fn.signature);
            if (ms != null && !ms.equals(fn.signature)) {
                fn.signature = ms;
                dirty = true;
            }
        }

        for (MethodNode mn : cn.methods) {
            String mdesc = mapDesc(mn.desc);
            if (!mn.desc.equals(mdesc)) {
                mn.desc = mdesc;
                dirty = true;
            }
            String msig = mapSig(mn.signature);
            if (msig != null && !msig.equals(mn.signature)) {
                mn.signature = msig;
                dirty = true;
            }
            if (mn.localVariables != null) {
                for (LocalVariableNode lv : mn.localVariables) {
                    String lvd = mapDesc(lv.desc);
                    if (!lv.desc.equals(lvd)) {
                        lv.desc = lvd;
                        dirty = true;
                    }
                    String lvs = mapSig(lv.signature);
                    if (lvs != null && !lvs.equals(lv.signature)) {
                        lv.signature = lvs;
                        dirty = true;
                    }
                }
            }
            if (mn.tryCatchBlocks != null) {
                for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                    if (tcb.type != null) {
                        String mt = mapInternal(tcb.type);
                        if (!tcb.type.equals(mt)) {
                            tcb.type = mt;
                            dirty = true;
                        }
                    }
                }
            }

            // Walk instructions (snapshot next before potential insertions/replacements)
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof TypeInsnNode ti) {
                    String md = mapInternal(ti.desc);
                    if (!ti.desc.equals(md)) {
                        ti.desc = md;
                        dirty = true;
                    }
                } else if (n instanceof FieldInsnNode fi) {
                    String mo = mapInternal(fi.owner);
                    String md = mapDesc(fi.desc);
                    if (!fi.owner.equals(mo) || !fi.desc.equals(md)) {
                        fi.owner = mo;
                        fi.desc = md;
                        dirty = true;
                    }
                } else if (n instanceof MethodInsnNode mi) {
                    String mo = mapInternal(mi.owner);
                    String md = mapDesc(mi.desc);
                    if (!mi.owner.equals(mo) || !mi.desc.equals(md)) {
                        mi.owner = mo;
                        mi.desc = md;
                        dirty = true;
                    }

                    // Rewrite individual changed MC 26.4 method calls
                    if (UPSCALE.equals(mi.owner) && "cellSizeXz".equals(mi.name) && "()I".equals(mi.desc)) {
                        mi.name = "x";
                        mi.desc = "()L" + UPSCALE_AXIS + ";";
                        mn.instructions.insert(mi, new MethodInsnNode(INVOKEVIRTUAL, UPSCALE_AXIS, "cellSize", "()I", false));
                        dirty = true;
                    } else if (UPSCALE.equals(mi.owner) && "cellSizeY".equals(mi.name) && "()I".equals(mi.desc)) {
                        mi.name = "y";
                        mi.desc = "()L" + UPSCALE_AXIS + ";";
                        mn.instructions.insert(mi, new MethodInsnNode(INVOKEVIRTUAL, UPSCALE_AXIS, "cellSize", "()I", false));
                        dirty = true;
                    } else if ("net/minecraft/world/level/WorldGenLevel".equals(mi.owner)
                            && "getUncachedNoiseBiome".equals(mi.name)
                            && "(III)Lnet/minecraft/core/Holder;".equals(mi.desc)) {
                        mi.name = "getBiome";
                        dirty = true;
                    } else if ("net/minecraft/world/level/chunk/ChunkGenerator".equals(mi.owner)
                            && "getBaseHeight".equals(mi.name)
                            && "(IILnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/world/level/LevelHeightAccessor;Lnet/minecraft/world/level/levelgen/RandomState;)I".equals(mi.desc)) {
                        mi.name = "getFirstFreeHeight";
                        dirty = true;
                    } else if ("net/minecraft/world/level/levelgen/RandomState".equals(mi.owner)
                            && "create".equals(mi.name)
                            && "(Lnet/minecraft/core/HolderGetter;JLnet/minecraft/world/level/levelgen/NoiseGeneratorSettings;)Lnet/minecraft/world/level/levelgen/RandomState;".equals(mi.desc)) {
                        mi.name = "createForTesting";
                        dirty = true;
                    } else if ("net/minecraft/world/level/levelgen/RandomState".equals(mi.owner)
                            && "surfaceSystem".equals(mi.name)
                            && "()Lnet/minecraft/world/level/levelgen/material/MaterialSystem;".equals(mi.desc)) {
                        mi.name = "materialSystem";
                        dirty = true;
                    } else if ("net/minecraft/resources/RegistryOps".equals(mi.owner)
                            && "create".equals(mi.name)
                            && "(Lcom/mojang/serialization/DynamicOps;Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/resources/RegistryOps;".equals(mi.desc)) {
                        mi.desc = "(Lcom/mojang/serialization/DynamicOps;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/resources/RegistryOps;";
                        dirty = true;
                    } else if ("net/minecraft/util/Mth".equals(mi.owner)
                            && "clamp".equals(mi.name)
                            && "(III)I".equals(mi.desc)) {
                        mi.owner = COMPAT;
                        dirty = true;
                    } else if ("net/minecraft/world/level/levelgen/structure/Structure".equals(mi.owner)
                            && "generate".equals(mi.name)
                            && "(Lnet/minecraft/core/Holder;Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/world/level/biome/BiomeSource;Lnet/minecraft/world/level/biome/Climate$Sampler;Lnet/minecraft/world/level/levelgen/RandomState;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager;JLnet/minecraft/world/level/ChunkPos;ILnet/minecraft/world/level/LevelHeightAccessor;Ljava/util/function/Predicate;)Lnet/minecraft/world/level/levelgen/structure/StructureStart;".equals(mi.desc)) {
                        mi.setOpcode(INVOKESTATIC);
                        mi.owner = COMPAT;
                        mi.name = "generateStructure";
                        mi.desc = "(Lnet/minecraft/world/level/levelgen/structure/Structure;Lnet/minecraft/core/Holder;Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/world/level/biome/BiomeSource;Lnet/minecraft/world/level/biome/Climate$Sampler;Lnet/minecraft/world/level/levelgen/RandomState;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager;JLnet/minecraft/world/level/ChunkPos;ILnet/minecraft/world/level/LevelHeightAccessor;Ljava/util/function/Predicate;)Lnet/minecraft/world/level/levelgen/structure/StructureStart;";
                        mi.itf = false;
                        dirty = true;
                    } else if ("net/minecraft/world/level/levelgen/structure/StructureStart".equals(mi.owner)
                            && "isValid".equals(mi.name)
                            && "()Z".equals(mi.desc)) {
                        mi.setOpcode(INVOKESTATIC);
                        mi.owner = COMPAT;
                        mi.name = "isStructureValid";
                        mi.desc = "(Lnet/minecraft/world/level/levelgen/structure/StructureStart;)Z";
                        mi.itf = false;
                        dirty = true;
                    } else if (CYCLE_BUILDER.equals(mi.owner)
                            && "withValues".equals(mi.name)
                            && ("(Ljava/util/Collection;)L" + CYCLE_BUILDER + ";").equals(mi.desc)) {
                        mi.desc = "(Ljava/util/Collection;)L" + ABS_CYCLE_BUILDER + ";";
                        mn.instructions.insert(mi, new TypeInsnNode(CHECKCAST, CYCLE_BUILDER));
                        dirty = true;
                    } else if ("net/minecraft/client/gui/screens/Screen".equals(mi.owner)
                            && "extractRenderState".equals(mi.name)
                            && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V".equals(mi.desc)) {
                        // Stack before call: [this, guiGraphics, mouseX(I), mouseY(I), partialTick(F)]
                        InsnList pops = new InsnList();
                        pops.add(new InsnNode(POP));
                        pops.add(new InsnNode(POP));
                        pops.add(new InsnNode(POP));
                        mn.instructions.insertBefore(mi, pops);
                        mi.desc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
                        dirty = true;
                    } else if ("com/mojang/brigadier/arguments/IntegerArgumentType".equals(mi.owner)
                            && "integer".equals(mi.name)
                            && ("()Lcom/mojang/brigadier/arguments/IntegerArgumentType;".equals(mi.desc)
                                    || "(I)Lcom/mojang/brigadier/arguments/IntegerArgumentType;".equals(mi.desc)
                                    || "(II)Lcom/mojang/brigadier/arguments/IntegerArgumentType;".equals(mi.desc))) {
                        mi.owner = "net/minecraft/commands/arguments/IntegerArgument";
                        mi.desc = mi.desc.replace(
                                "Lcom/mojang/brigadier/arguments/IntegerArgumentType;",
                                "Lcom/mojang/brigadier/arguments/ArgumentType;");
                        dirty = true;
                    } else if ("com/mojang/brigadier/arguments/IntegerArgumentType".equals(mi.owner)
                            && "getInteger".equals(mi.name)
                            && "(Lcom/mojang/brigadier/context/CommandContext;Ljava/lang/String;)I".equals(mi.desc)) {
                        mi.owner = "net/minecraft/commands/arguments/IntegerArgument";
                        dirty = true;
                    } else if ("com/mojang/brigadier/arguments/LongArgumentType".equals(mi.owner)
                            && "longArg".equals(mi.name)
                            && ("()Lcom/mojang/brigadier/arguments/LongArgumentType;".equals(mi.desc)
                                    || "(J)Lcom/mojang/brigadier/arguments/LongArgumentType;".equals(mi.desc)
                                    || "(JJ)Lcom/mojang/brigadier/arguments/LongArgumentType;".equals(mi.desc))) {
                        mi.owner = "net/minecraft/commands/arguments/LongArgument";
                        mi.desc = mi.desc.replace(
                                "Lcom/mojang/brigadier/arguments/LongArgumentType;",
                                "Lcom/mojang/brigadier/arguments/ArgumentType;");
                        dirty = true;
                    } else if ("com/mojang/brigadier/arguments/LongArgumentType".equals(mi.owner)
                            && "getLong".equals(mi.name)
                            && "(Lcom/mojang/brigadier/context/CommandContext;Ljava/lang/String;)J".equals(mi.desc)) {
                        mi.owner = "net/minecraft/commands/arguments/LongArgument";
                        dirty = true;
                    }
                } else if (n instanceof InvokeDynamicInsnNode indy) {
                    String md = mapDesc(indy.desc);
                    if (!indy.desc.equals(md)) {
                        indy.desc = md;
                        dirty = true;
                    }
                    if (indy.bsmArgs != null) {
                        for (int i = 0; i < indy.bsmArgs.length; i++) {
                            Object orig = indy.bsmArgs[i];
                            Object mapped = mapBsmArg(orig);
                            if (mapped != orig) {
                                indy.bsmArgs[i] = mapped;
                                dirty = true;
                            }
                        }
                    }
                } else if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Type t) {
                    String td = t.getDescriptor();
                    String mtd = mapDesc(td);
                    if (!td.equals(mtd)) {
                        ldc.cst = Type.getType(mtd);
                        dirty = true;
                    }
                } else if (n instanceof MultiANewArrayInsnNode ma) {
                    String md = mapDesc(ma.desc);
                    if (!ma.desc.equals(md)) {
                        ma.desc = md;
                        dirty = true;
                    }
                } else if (n instanceof FrameNode fn) {
                    if (remapFrames(fn.local)) {
                        dirty = true;
                    }
                    if (remapFrames(fn.stack)) {
                        dirty = true;
                    }
                }
                n = next;
            }
        }

        // 2. Class-specific method ports
        if (CMD_CLASS.equals(cn.name)) {
            dirty |= patchCommandPermission(cn);
        } else if (NF_PLATFORM.equals(cn.name)) {
            dirty |= patchDynamicRegistries(cn);
        } else if (CONFIG_SCREEN.equals(cn.name)) {
            dirty |= patchConfigScreen(cn);
        } else if (EXT_LOD.equals(cn.name)) {
            dirty |= patchExtendedLod(cn);
        } else if (TREE_STANDIN.equals(cn.name)) {
            dirty |= patchTreeGrowerStandIn(cn);
        } else if (WG_INJ_ACC.equals(cn.name) || WG_BINDING.equals(cn.name) || WG_CLEANUP.equals(cn.name)) {
            dirty |= patchWorldGeneratorInjectorMap(cn);
        }

        return dirty;
    }

    private static boolean patchCommandPermission(ClassNode cn) {
        boolean dirty = false;
        for (MethodNode mn : cn.methods) {
            // 1. Replace raw Predicate lambda in register() with MC 26.4 PermissionProviderCheck
            //    so CommandBox.convertNodePermissionCheck / SuggestionBox.fromFullTree accepts it.
            if ("register".equals(mn.name)
                    && "(Lcom/mojang/brigadier/CommandDispatcher;)V".equals(mn.desc)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n instanceof InvokeDynamicInsnNode indy
                            && "test".equals(indy.name)
                            && "()Ljava/util/function/Predicate;".equals(indy.desc)) {
                        InsnList perm = new InsnList();
                        perm.add(new TypeInsnNode(NEW, "net/minecraft/server/permissions/PermissionCheck$Require"));
                        perm.add(new InsnNode(DUP));
                        perm.add(new FieldInsnNode(
                                GETSTATIC,
                                "net/minecraft/server/permissions/Permissions",
                                "COMMANDS_GAMEMASTER",
                                "Lnet/minecraft/server/permissions/Permission;"));
                        perm.add(new MethodInsnNode(
                                INVOKESPECIAL,
                                "net/minecraft/server/permissions/PermissionCheck$Require",
                                "<init>",
                                "(Lnet/minecraft/server/permissions/Permission;)V",
                                false));
                        perm.add(new MethodInsnNode(
                                INVOKESTATIC,
                                "net/minecraft/commands/Commands",
                                "hasPermission",
                                "(Lnet/minecraft/server/permissions/PermissionCheck;)Lnet/minecraft/server/permissions/PermissionProviderCheck;",
                                false));
                        mn.instructions.insertBefore(indy, perm);
                        mn.instructions.remove(indy);
                        dirty = true;
                    }
                    n = next;
                }
            }
            // 2. Also update lambda$register$0 body so no dead reference to removed LEVEL_GAMEMASTERS remains.
            if (!"lambda$register$0".equals(mn.name)
                    || !"(Lnet/minecraft/commands/CommandSourceStack;)Z".equals(mn.desc)) {
                continue;
            }
            boolean hasOld = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "LEVEL_GAMEMASTERS".equals(fi.name)) {
                    hasOld = true;
                    break;
                }
            }
            if (!hasOld) {
                continue;
            }
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            if (mn.localVariables != null) {
                mn.localVariables.clear();
            }
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(
                    INVOKEVIRTUAL,
                    "net/minecraft/commands/CommandSourceStack",
                    "permissions",
                    "()Lnet/minecraft/server/permissions/PermissionSet;",
                    false));
            il.add(new FieldInsnNode(
                    GETSTATIC,
                    "net/minecraft/server/permissions/Permissions",
                    "COMMANDS_GAMEMASTER",
                    "Lnet/minecraft/server/permissions/Permission;"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE,
                    "net/minecraft/server/permissions/PermissionSet",
                    "hasPermission",
                    "(Lnet/minecraft/server/permissions/Permission;)Z",
                    true));
            il.add(new InsnNode(IRETURN));
            dirty = true;
        }
        return dirty;
    }

    private static boolean patchDynamicRegistries(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"dynamicRegistries".equals(mn.name) || !"()Ljava/util/List;".equals(mn.desc)) {
                continue;
            }
            boolean hasOld = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getDataPackRegistries".equals(mi.name)) {
                    hasOld = true;
                    break;
                }
            }
            if (!hasOld) {
                return false;
            }
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            if (mn.localVariables != null) {
                mn.localVariables.clear();
            }
            InsnList il = mn.instructions;
            il.add(new MethodInsnNode(
                    INVOKESTATIC,
                    "net/neoforged/neoforge/registries/DataPackRegistriesHooks",
                    "getWorldRegistriesWithDimensions",
                    "()Ljava/util/stream/Stream;",
                    false));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE,
                    "java/util/stream/Stream",
                    "toList",
                    "()Ljava/util/List;",
                    true));
            il.add(new InsnNode(ARETURN));
            return true;
        }
        return false;
    }

    private static boolean patchConfigScreen(ClassNode cn) {
        boolean dirty = false;
        // 1. Update lambda$init$0..7 param 1 CycleButton -> AbstractCycleButton and their InvokeDynamic refs
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$init$") && mn.desc.startsWith("(L" + CYCLE_BTN + ";")) {
                mn.desc = "(L" + ABS_CYCLE_BTN + ";" + mn.desc.substring(2 + CYCLE_BTN.length() + 1);
                if (mn.localVariables != null) {
                    for (LocalVariableNode lv : mn.localVariables) {
                        if (("L" + CYCLE_BTN + ";").equals(lv.desc)) {
                            lv.desc = "L" + ABS_CYCLE_BTN + ";";
                        }
                    }
                }
                dirty = true;
            }
            if ("init".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof InvokeDynamicInsnNode indy
                            && "onValueChange".equals(indy.name)
                            && indy.bsmArgs != null) {
                        for (int i = 0; i < indy.bsmArgs.length; i++) {
                            Object a = indy.bsmArgs[i];
                            if (a instanceof Type t) {
                                String d = t.getDescriptor();
                                String nd = d.replace("L" + CYCLE_BTN + ";", "L" + ABS_CYCLE_BTN + ";");
                                if (!d.equals(nd)) {
                                    indy.bsmArgs[i] = Type.getType(nd);
                                    dirty = true;
                                }
                            } else if (a instanceof Handle h && h.getName().startsWith("lambda$init$")) {
                                String nd = h.getDesc().replace("L" + CYCLE_BTN + ";", "L" + ABS_CYCLE_BTN + ";");
                                if (!h.getDesc().equals(nd)) {
                                    indy.bsmArgs[i] = new Handle(h.getTag(), h.getOwner(), h.getName(), nd, h.isInterface());
                                    dirty = true;
                                }
                            }
                        }
                    }
                }
            }
        }
        // 2. Add 1-arg MC 26.4 override extractRenderState(GuiGraphicsExtractor) -> extractRenderState(g, 0, 0, 0f)
        boolean has1Arg = false;
        for (MethodNode mn : cn.methods) {
            if ("extractRenderState".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V".equals(mn.desc)) {
                has1Arg = true;
                break;
            }
        }
        if (!has1Arg) {
            MethodNode bridge = new MethodNode(
                    ACC_PUBLIC,
                    "extractRenderState",
                    "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V",
                    null,
                    null);
            bridge.instructions.add(new VarInsnNode(ALOAD, 0));
            bridge.instructions.add(new VarInsnNode(ALOAD, 1));
            bridge.instructions.add(new InsnNode(ICONST_0));
            bridge.instructions.add(new InsnNode(ICONST_0));
            bridge.instructions.add(new InsnNode(FCONST_0));
            bridge.instructions.add(new MethodInsnNode(
                    INVOKEVIRTUAL,
                    CONFIG_SCREEN,
                    "extractRenderState",
                    "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V",
                    false));
            bridge.instructions.add(new InsnNode(RETURN));
            cn.methods.add(bridge);
            dirty = true;
        }
        return dirty;
    }

    private static boolean patchExtendedLod(ClassNode cn) {
        boolean dirty = false;
        for (MethodNode mn : cn.methods) {
            boolean isBegin = "beginTerrainPass".equals(mn.name) && "(I)V".equals(mn.desc);
            boolean isBefore = "beforeDraw".equals(mn.name)
                    && "(Lmobius/seedrenderer/dh/ScaledLodBuffer;)V".equals(mn.desc);
            if (!isBegin && !isBefore) {
                continue;
            }
            boolean hasGl = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("org/lwjgl/opengl/")) {
                    hasGl = true;
                    break;
                }
            }
            if (!hasGl) {
                continue;
            }
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            if (mn.localVariables != null) {
                mn.localVariables.clear();
            }
            mn.instructions.add(new InsnNode(RETURN));
            dirty = true;
        }
        return dirty;
    }

    private static boolean patchTreeGrowerStandIn(ClassNode cn) {
        boolean dirty = false;
        for (MethodNode mn : cn.methods) {
            if (!"recognise".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                    boolean isGetBiomeManager = false;
                    for (Object a : indy.bsmArgs) {
                        if (a instanceof Handle h
                                && "net/minecraft/world/level/LevelReader".equals(h.getOwner())
                                && "getBiomeManager".equals(h.getName())) {
                            isGetBiomeManager = true;
                            break;
                        }
                    }
                    if (isGetBiomeManager) {
                        // Sequence: aload_0; getstatic BIOME_MANAGER; aload_1; dup;
                        //           invokestatic Objects.requireNonNull; pop; invokedynamic; invokevirtual learn
                        AbstractInsnNode start = indy;
                        while (start != null) {
                            if (start instanceof FieldInsnNode fi
                                    && fi.getOpcode() == GETSTATIC
                                    && "BIOME_MANAGER".equals(fi.name)) {
                                if (start.getPrevious() instanceof VarInsnNode vi
                                        && vi.getOpcode() == ALOAD
                                        && vi.var == 0) {
                                    start = vi;
                                }
                                break;
                            }
                            start = start.getPrevious();
                        }
                        AbstractInsnNode end = indy.getNext();
                        if (start != null
                                && end instanceof MethodInsnNode mi
                                && mi.getOpcode() == INVOKEVIRTUAL
                                && "learn".equals(mi.name)) {
                            next = end.getNext();
                            for (AbstractInsnNode cur = start; cur != next; ) {
                                AbstractInsnNode curNext = cur.getNext();
                                mn.instructions.remove(cur);
                                cur = curNext;
                            }
                            dirty = true;
                        }
                    }
                }
                n = next;
            }
        }
        return dirty;
    }

    private static boolean patchWorldGeneratorInjectorMap(ClassNode cn) {
        final String oldMap = "java/util/HashMap";
        final String newMap = "java/util/concurrent/ConcurrentHashMap";
        boolean dirty = false;
        for (MethodNode mn : cn.methods) {
            boolean targetMethod = WG_INJ_ACC.equals(cn.name)
                    || (WG_BINDING.equals(cn.name) && "standDownFromLevel".equals(mn.name))
                    || (WG_CLEANUP.equals(cn.name) && "dropGeneratorBindings".equals(mn.name));
            if (!targetMethod) {
                continue;
            }
            if (mn.desc.contains("L" + oldMap + ";")) {
                mn.desc = mn.desc.replace("L" + oldMap + ";", "L" + newMap + ";");
                dirty = true;
            }
            if (mn.signature != null && mn.signature.contains("L" + oldMap)) {
                mn.signature = mn.signature.replace("L" + oldMap, "L" + newMap);
                dirty = true;
            }
            if (mn.localVariables != null) {
                for (LocalVariableNode lv : mn.localVariables) {
                    if (lv.desc != null && lv.desc.contains("L" + oldMap + ";")) {
                        lv.desc = lv.desc.replace("L" + oldMap + ";", "L" + newMap + ";");
                        dirty = true;
                    }
                    if (lv.signature != null && lv.signature.contains("L" + oldMap)) {
                        lv.signature = lv.signature.replace("L" + oldMap, "L" + newMap);
                        dirty = true;
                    }
                }
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (oldMap.equals(mi.owner)) {
                        mi.owner = newMap;
                        dirty = true;
                    }
                    if (mi.desc.contains("L" + oldMap + ";")) {
                        mi.desc = mi.desc.replace("L" + oldMap + ";", "L" + newMap + ";");
                        dirty = true;
                    }
                } else if (n instanceof FrameNode fn) {
                    if (fn.local != null) {
                        for (int i = 0; i < fn.local.size(); i++) {
                            if (oldMap.equals(fn.local.get(i))) {
                                fn.local.set(i, newMap);
                                dirty = true;
                            }
                        }
                    }
                    if (fn.stack != null) {
                        for (int i = 0; i < fn.stack.size(); i++) {
                            if (oldMap.equals(fn.stack.get(i))) {
                                fn.stack.set(i, newMap);
                                dirty = true;
                            }
                        }
                    }
                }
            }
        }
        return dirty;
    }

    private static ClassNode buildCompatClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = COMPAT;
        cn.superName = "java/lang/Object";

        // public static int clamp(int value, int min, int max)
        MethodNode mClamp = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clamp", "(III)I", null, null);
        mClamp.instructions.add(new VarInsnNode(ILOAD, 2));
        mClamp.instructions.add(new VarInsnNode(ILOAD, 1));
        mClamp.instructions.add(new VarInsnNode(ILOAD, 0));
        mClamp.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        mClamp.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        mClamp.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mClamp);

        // public static boolean isStructureValid(StructureStart start)
        MethodNode mValid = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "isStructureValid",
                "(Lnet/minecraft/world/level/levelgen/structure/StructureStart;)Z",
                null,
                null);
        LabelNode lFalse = new LabelNode();
        mValid.instructions.add(new VarInsnNode(ALOAD, 0));
        mValid.instructions.add(new JumpInsnNode(IFNULL, lFalse));
        mValid.instructions.add(new VarInsnNode(ALOAD, 0));
        mValid.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/world/level/levelgen/structure/StructureStart",
                "getPieces",
                "()Ljava/util/List;",
                false));
        mValid.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mValid.instructions.add(new JumpInsnNode(IFNE, lFalse));
        mValid.instructions.add(new InsnNode(ICONST_1));
        mValid.instructions.add(new InsnNode(IRETURN));
        mValid.instructions.add(lFalse);
        mValid.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mValid.instructions.add(new InsnNode(ICONST_0));
        mValid.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mValid);

        // public static StructureStart generateStructure(Structure, Holder, ResourceKey, RegistryAccess,
        //   ChunkGenerator, BiomeSource, Climate$Sampler, RandomState, StructureTemplateManager,
        //   long seed, ChunkPos, int references(ignored), LevelHeightAccessor, Predicate)
        // slots: 0=struct, 1=holder, 2=key, 3=regAccess, 4=gen, 5=biomeSrc, 6=climate, 7=randState,
        //        8=templates, 9-10=seed(J), 11=chunkPos, 12=references(I), 13=height, 14=pred
        MethodNode mGen = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "generateStructure",
                "(Lnet/minecraft/world/level/levelgen/structure/Structure;"
                        + "Lnet/minecraft/core/Holder;"
                        + "Lnet/minecraft/resources/ResourceKey;"
                        + "Lnet/minecraft/core/RegistryAccess;"
                        + "Lnet/minecraft/world/level/chunk/ChunkGenerator;"
                        + "Lnet/minecraft/world/level/biome/BiomeSource;"
                        + "Lnet/minecraft/world/level/biome/Climate$Sampler;"
                        + "Lnet/minecraft/world/level/levelgen/RandomState;"
                        + "Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager;"
                        + "JLnet/minecraft/world/level/ChunkPos;I"
                        + "Lnet/minecraft/world/level/LevelHeightAccessor;"
                        + "Ljava/util/function/Predicate;)"
                        + "Lnet/minecraft/world/level/levelgen/structure/StructureStart;",
                null,
                null);
        InsnList gl = mGen.instructions;
        gl.add(new VarInsnNode(ALOAD, 0));
        gl.add(new VarInsnNode(ALOAD, 1));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new VarInsnNode(ALOAD, 3));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new VarInsnNode(ALOAD, 5));
        gl.add(new VarInsnNode(ALOAD, 6));
        gl.add(new VarInsnNode(ALOAD, 7));
        gl.add(new VarInsnNode(ALOAD, 8));
        gl.add(new VarInsnNode(LLOAD, 9));
        gl.add(new VarInsnNode(ALOAD, 11));
        gl.add(new VarInsnNode(ALOAD, 13));
        gl.add(new VarInsnNode(ALOAD, 14));
        gl.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/world/level/levelgen/structure/Structure",
                "generate",
                "(Lnet/minecraft/core/Holder;"
                        + "Lnet/minecraft/resources/ResourceKey;"
                        + "Lnet/minecraft/core/HolderGetter$Provider;"
                        + "Lnet/minecraft/world/level/chunk/ChunkGenerator;"
                        + "Lnet/minecraft/world/level/biome/BiomeSource;"
                        + "Lnet/minecraft/world/level/biome/Climate$Sampler;"
                        + "Lnet/minecraft/world/level/levelgen/RandomState;"
                        + "Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager;"
                        + "JLnet/minecraft/world/level/ChunkPos;"
                        + "Lnet/minecraft/world/level/LevelHeightAccessor;"
                        + "Ljava/util/function/Predicate;)"
                        + "Lnet/minecraft/world/level/levelgen/structure/StructureStart;",
                false));
        gl.add(new InsnNode(ARETURN));
        cn.methods.add(mGen);

        return cn;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "SeedGenPortPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "SeedGenPortPatcher", mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def patch_mixin_json(raw: bytes) -> tuple[bytes, bool]:
    obj = json.loads(raw.decode("utf-8"))
    mixins = obj.get("mixins", [])
    filtered = [m for m in mixins if m not in OPENGL_EXTENDED_MIXINS]
    if len(filtered) == len(mixins):
        return raw, False
    obj["mixins"] = filtered
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8"), True


def patch_at_cfg(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if AT_LINE in text:
        return raw, False
    if not text.endswith("\n"):
        text += "\n"
    text += "# ChunkGenerator.featuresPerStep - matches seedrenderer.accesswidener for NeoForge.\n"
    text += AT_LINE + "\n"
    return text.encode("utf-8"), True


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".seedgen_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Port Distant Horizons SeedGen 0.9.1 (26.3) to MC 26.4")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply MC 26.4 port deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Path to DistantHorizonsSeedGen JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (MARKER_CLASS, MIXIN_JSON, AT_CFG):
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req}", file=sys.stderr)
                return 2
        mixin_bytes, mixin_pending = patch_mixin_json(zf.read(MIXIN_JSON))
        at_bytes, at_pending = patch_at_cfg(zf.read(AT_CFG))
        class_entries = {n: zf.read(n) for n in names if n.endswith(".class")}

    with tempfile.TemporaryDirectory(prefix="seedgen_26_4_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in class_entries.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_asm_check = run_asm("check", work_dir)
        if rc_asm_check not in (0, 1):
            return 2
        asm_pending = rc_asm_check == 1
        any_pending = mixin_pending or at_pending or asm_pending

        if args.check:
            status = "pending" if any_pending else "up-to-date"
            print(
                f"{jar_path.name}: mixin_pending={mixin_pending} at_pending={at_pending} "
                f"asm_pending={asm_pending} ({status})"
            )
            return 1 if any_pending else 0

        if not any_pending:
            print(f"{jar_path.name}: already up-to-date")
            return 0

        replacements: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        if mixin_pending:
            replacements[MIXIN_JSON] = mixin_bytes
        if at_pending:
            replacements[AT_CFG] = at_bytes

        if asm_pending:
            rc_apply = run_asm("apply", work_dir)
            if rc_apply != 0:
                return 2
            for entry, orig in class_entries.items():
                updated = (work_dir / entry).read_bytes()
                if updated != orig:
                    replacements[entry] = updated
            compat_file = work_dir / COMPAT_CLASS
            if compat_file.is_file():
                compat_bytes = compat_file.read_bytes()
                if COMPAT_CLASS in class_entries:
                    replacements[COMPAT_CLASS] = compat_bytes
                else:
                    additions[COMPAT_CLASS] = compat_bytes

        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(
            f"{jar_path.name}: ported to MC 26.4 (modified={len(replacements)} added={len(additions)})"
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
