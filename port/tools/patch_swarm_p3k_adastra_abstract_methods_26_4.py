#!/usr/bin/env python3
"""p3k MC 26.4 patcher: fix all 46 AbstractMethodError defects + unregistered LevelRendererAccessor in Ad Astra.

Root cause (board #462 / #463 / #465 / #473):
  `adastra-26.4-1.16.26-neoforge.jar` had 4 `INVOKESPECIAL` calls targeting abstract
  `Entity` save/load methods, 42 missing MC 26.4 abstract superclass implementations,
  and 1 unregistered referenced accessor mixin (`LevelRendererAccessor`):
    1. `Vehicle` and `AirVortex`: `Pass36Compat` already bridges `ValueInput`/`ValueOutput`
       to `CompoundTag` save/load methods, but left `invokespecial Entity.<add|read>AdditionalSaveData`
       at bytecode 0..2 even though `Entity.<add|read>AdditionalSaveData` are `abstract` in MC 26.4
       (crashing `/summon ad_astra:tier_1_rocket` and all Rocket/Rover/Lander save/load).
    2. `Vehicle` (covers `Rocket`, `Rover`, `Lander`), `AirVortex`, and `VehiclePart`:
       missing `Entity.hurtServer(ServerLevel, DamageSource, float)Z`; `VehiclePart` also
       missing `Entity.<read|add>AdditionalSaveData(ValueInput|ValueOutput)V`.
    3. `CratersBiomeSource`: missing `BiomeSource.createResolver(Climate$Sampler)NoiseBiomeResolver`.
    4. `OxygenBubbleParticle`: missing `SingleQuadParticle.getLayer()SingleQuadParticle$Layer`.
    5. `ConfigurationWidget` (covers `EnergyBarWidget`, `FluidBarWidget`, `SlotWidget`),
       `VolumeButton`, and `FlagUrlScreen$1`: missing 1-arg MC 26.4 `extractWidgetRenderState` /
       `extractContents` overrides.
    6. `RocketRenderer`, `RoverRenderer`, `LanderRenderer`, all 12 mob renderers, and
       `SulfurCreeperChargeFeatureRenderer`: missing MC 26.4 `createRenderState()`,
       `getTextureLocation(LivingEntityRenderState)`, and `isPowered(EntityRenderState)`;
       plus the 8 direct-`EntityModel` models passed `Pass38ClientCompat.emptyModelPart()`
       to `super(ModelPart)` instead of their baked `ModelPart` argument.
    7. `LevelRendererAccessor` (not listed in `adastra*.mixins.json`, and its 3 MC 1.21
       `LevelRenderer` targets `doesMobEffectBlockSky`/`skyBuffer`/`ticks` are gone in MC 26.4):
       referenced by `ModSkyRenderer` and `DimensionRenderingUtils`, causing
       `IllegalClassLoadError` on Ad Astra planet sky rendering.

Fix (`adastra-26.4-1.16.26-neoforge.jar`, deterministic & idempotent OW2 ASM 9.x):
  - Strips abstract `invokespecial Entity.<add|read>AdditionalSaveData` in `Vehicle` and
    `AirVortex` (preserving full `Pass36Compat` `CompoundTag` persistence for fuel, inventory,
    launch state, speed, and angle).
  - Adds `hurtServer` delegating to existing `hurt(DamageSource, float)` on `Vehicle` and
    `VehiclePart` (and `return false` on invulnerable `AirVortex`), plus `ValueInput`/
    `ValueOutput` overrides on `VehiclePart`.
  - Adds `createResolver(Climate$Sampler)` delegating to `getNoiseBiome(x, y, z, sampler)`
    on `CratersBiomeSource`, `getLayer()` (`TRANSLUCENT`) on `OxygenBubbleParticle`, and
    1-arg GUI `extractWidgetRenderState`/`extractContents` bridges on `ConfigurationWidget`,
    `VolumeButton`, and `FlagUrlScreen$1`.
  - Adds `createRenderState()` (using matching `VillagerRenderState` / `HumanoidRenderState` /
    `LivingEntityRenderState` / `EntityRenderState` to prevent `setupAnim` `ClassCastException`),
    `getTextureLocation(LivingEntityRenderState)` on all 12 mob renderers, `submit(...)` model
    submission on `RocketRenderer`/`RoverRenderer`/`LanderRenderer`, `isPowered(EntityRenderState)`
    on `SulfurCreeperChargeFeatureRenderer`, and wires `aload_1` to `EntityModel.<init>` on
    the 8 direct-`EntityModel` models so rockets, rovers, landers, and mobs render visibly.
  - Replaces the 3 `LevelRendererAccessor` call sites in `ModSkyRenderer` (`inFog` checks
    `POWDER_SNOW`/`LAVA`, `renderSky` constructs `new ClientCompat$VertexBuffer(null)`) and
    `DimensionRenderingUtils.getTicks()` (`mc.level != null ? (int) mc.level.getDefaultClockTime() : 0`)
    and removes `LevelRendererAccessor.class` from the jar.

Usage:
  python -B port/tools/patch_swarm_p3k_adastra_abstract_methods_26_4.py --check <mods_dir|jar>... [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3k_adastra_abstract_methods_26_4.py --apply <mods_dir|jar>... [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

ADASTRA_JAR = "adastra-26.4-1.16.26-neoforge.jar"
TARGET_JARS = (ADASTRA_JAR,)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3kAdAstraPatcher {
    private static final String ADASTRA_JAR = "adastra-26.4-1.16.26-neoforge.jar";

    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String VALUE_INPUT = "net/minecraft/world/level/storage/ValueInput";
    private static final String VALUE_OUTPUT = "net/minecraft/world/level/storage/ValueOutput";
    private static final String READ_SAVE_DESC = "(L" + VALUE_INPUT + ";)V";
    private static final String ADD_SAVE_DESC = "(L" + VALUE_OUTPUT + ";)V";
    private static final String HURT_SERVER_DESC =
        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/damagesource/DamageSource;F)Z";
    private static final String LEGACY_HURT_DESC =
        "(Lnet/minecraft/world/damagesource/DamageSource;F)Z";

    private static final String GUI_EXTRACTOR = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String GUI_1ARG_DESC = "(L" + GUI_EXTRACTOR + ";)V";
    private static final String GUI_4ARG_DESC = "(L" + GUI_EXTRACTOR + ";IIF)V";
    private static final String ABSTRACT_BUTTON = "net/minecraft/client/gui/components/AbstractButton";
    private static final String ABSTRACT_WIDGET = "net/minecraft/client/gui/components/AbstractWidget";
    private static final String HOVERED_TEXT_EFFECTS =
        "net/minecraft/client/gui/GuiGraphicsExtractor$HoveredTextEffects";
    private static final String ACTIVE_TEXT_COLLECTOR = "net/minecraft/client/gui/ActiveTextCollector";

    private static final String PARTICLE_LAYER = "net/minecraft/client/particle/SingleQuadParticle$Layer";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";

    private static final String CLIMATE_SAMPLER = "net/minecraft/world/level/biome/Climate$Sampler";
    private static final String NOISE_BIOME_RESOLVER = "net/minecraft/world/level/biome/NoiseBiomeResolver";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String METAFACTORY_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;";

    private static final String ENTITY_RENDERER = "net/minecraft/client/renderer/entity/EntityRenderer";
    private static final String ENTITY_RENDER_STATE =
        "net/minecraft/client/renderer/entity/state/EntityRenderState";
    private static final String LIVING_RENDER_STATE =
        "net/minecraft/client/renderer/entity/state/LivingEntityRenderState";
    private static final String VILLAGER_RENDER_STATE =
        "net/minecraft/client/renderer/entity/state/VillagerRenderState";
    private static final String HUMANOID_RENDER_STATE =
        "net/minecraft/client/renderer/entity/state/HumanoidRenderState";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String CAMERA_RENDER_STATE =
        "net/minecraft/client/renderer/state/level/CameraRenderState";
    private static final String ENTITY_MODEL = "net/minecraft/client/model/EntityModel";
    private static final String MODEL_PART = "net/minecraft/client/model/geom/ModelPart";
    private static final String RENDER_TYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String OVERLAY_TEXTURE = "net/minecraft/client/renderer/texture/OverlayTexture";
    private static final String PASS38_CLIENT = "earth/terrarium/adastra/client/compat264/Pass38ClientCompat";

    private static final String VEHICLE = "earth/terrarium/adastra/common/entities/vehicles/Vehicle";
    private static final String VEHICLE_PART = "earth/terrarium/adastra/common/entities/vehicles/VehiclePart";
    private static final String AIR_VORTEX = "earth/terrarium/adastra/common/entities/AirVortex";
    private static final String CRATERS_BIOME = "earth/terrarium/adastra/common/world/biome/CratersBiomeSource";
    private static final String OXYGEN_PARTICLE = "earth/terrarium/adastra/client/particle/OxygenBubbleParticle";
    private static final String CONFIG_WIDGET =
        "earth/terrarium/adastra/client/components/machines/ConfigurationWidget";
    private static final String VOLUME_BUTTON = "earth/terrarium/adastra/client/radio/screen/VolumeButton";
    private static final String FLAG_URL_BTN = "earth/terrarium/adastra/client/screens/blocks/FlagUrlScreen$1";
    private static final String SULFUR_LAYER =
        "earth/terrarium/adastra/client/renderers/entities/mobs/features/SulfurCreeperChargeFeatureRenderer";

    private static final String ROCKET_RENDERER =
        "earth/terrarium/adastra/client/renderers/entities/vehicles/RocketRenderer";
    private static final String ROVER_RENDERER =
        "earth/terrarium/adastra/client/renderers/entities/vehicles/RoverRenderer";
    private static final String LANDER_RENDERER =
        "earth/terrarium/adastra/client/renderers/entities/vehicles/LanderRenderer";
    private static final String MOD_SKY_RENDERER =
        "earth/terrarium/adastra/client/dimension/ModSkyRenderer";
    private static final String DIM_RENDERING_UTILS =
        "earth/terrarium/adastra/client/utils/DimensionRenderingUtils";
    private static final String LEVEL_RENDERER_ACCESSOR =
        "earth/terrarium/adastra/mixins/client/LevelRendererAccessor";
    private static final String LEVEL_RENDERER_ACCESSOR_ENTRY = LEVEL_RENDERER_ACCESSOR + ".class";
    private static final String CLIENT_COMPAT_VB =
        "earth/terrarium/adastra/compat264/ClientCompat$VertexBuffer";
    private static final String CLIENT_COMPAT_VU =
        "earth/terrarium/adastra/compat264/ClientCompat$VertexUsage";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String LEVEL_RENDERER = "net/minecraft/client/renderer/LevelRenderer";
    private static final String CAMERA = "net/minecraft/client/Camera";
    private static final String FOG_TYPE = "net/minecraft/world/level/material/FogType";

    private static final String[][] MOB_RENDERERS = new String[][] {
        {"earth/terrarium/adastra/client/renderers/entities/mobs/CorruptedLunarianRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/GlacianRamRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/LunarianRenderer", VILLAGER_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/LunarianWanderingTraderRenderer", VILLAGER_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/MartianRaptorRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/MoglerRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/PygroBruteRenderer", HUMANOID_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/PygroRenderer", HUMANOID_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/StarCrawlerRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/SulfurCreeperRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/ZombifiedMoglerRenderer", LIVING_RENDER_STATE},
        {"earth/terrarium/adastra/client/renderers/entities/mobs/ZombifiedPygroRenderer", HUMANOID_RENDER_STATE},
    };

    private static final String[] EMPTY_ROOT_MODELS = new String[] {
        "earth/terrarium/adastra/client/models/entities/vehicles/RocketModel",
        "earth/terrarium/adastra/client/models/entities/vehicles/RoverModel",
        "earth/terrarium/adastra/client/models/entities/vehicles/LanderModel",
        "earth/terrarium/adastra/client/models/entities/mobs/CorruptedLunarianModel",
        "earth/terrarium/adastra/client/models/entities/mobs/MartianRaptorModel",
        "earth/terrarium/adastra/client/models/entities/mobs/MoglerModel",
        "earth/terrarium/adastra/client/models/entities/mobs/StarCrawlerModel",
        "earth/terrarium/adastra/client/models/entities/mobs/SulfurCreeperModel",
    };

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmP3kAdAstraPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int pending = 0;
        boolean hardError = false;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (ADASTRA_JAR.equals(jarName)) {
                int rc = processJar(jarPath, jarName, apply);
                if (rc < 0) {
                    hardError = true;
                } else if (rc > 0) {
                    pending += rc;
                }
            }
        }
        if (hardError) {
            System.exit(2);
        }
        if (pending > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, BytePatcher> plan = new LinkedHashMap<>();
        plan.put(VEHICLE + ".class", b -> patchEntitySaveAndHurt(b, VEHICLE, true));
        plan.put(AIR_VORTEX + ".class", b -> patchEntitySaveAndHurt(b, AIR_VORTEX, false));
        plan.put(VEHICLE_PART + ".class", SwarmP3kAdAstraPatcher::patchVehiclePart);
        plan.put(CRATERS_BIOME + ".class", SwarmP3kAdAstraPatcher::patchCratersBiomeSource);
        plan.put(OXYGEN_PARTICLE + ".class", SwarmP3kAdAstraPatcher::patchOxygenBubbleParticle);
        plan.put(CONFIG_WIDGET + ".class", SwarmP3kAdAstraPatcher::patchConfigurationWidget);
        plan.put(VOLUME_BUTTON + ".class", SwarmP3kAdAstraPatcher::patchVolumeButton);
        plan.put(FLAG_URL_BTN + ".class", SwarmP3kAdAstraPatcher::patchFlagUrlButton);
        plan.put(SULFUR_LAYER + ".class", SwarmP3kAdAstraPatcher::patchSulfurCreeperLayer);
        plan.put(ROCKET_RENDERER + ".class", b -> patchVehicleRenderer(b, ROCKET_RENDERER, false));
        plan.put(ROVER_RENDERER + ".class", b -> patchVehicleRenderer(b, ROVER_RENDERER, true));
        plan.put(LANDER_RENDERER + ".class", b -> patchVehicleRenderer(b, LANDER_RENDERER, true));
        plan.put(MOD_SKY_RENDERER + ".class", SwarmP3kAdAstraPatcher::patchModSkyRenderer);
        plan.put(DIM_RENDERING_UTILS + ".class", SwarmP3kAdAstraPatcher::patchDimensionRenderingUtils);
        for (String[] mr : MOB_RENDERERS) {
            final String owner = mr[0];
            final String stateClass = mr[1];
            plan.put(owner + ".class", b -> patchMobRenderer(b, owner, stateClass));
        }
        for (String model : EMPTY_ROOT_MODELS) {
            plan.put(model + ".class", SwarmP3kAdAstraPatcher::patchModelRootCtor);
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        boolean hasDeadAccessor = false;
        int pending = 0;
        boolean hardError = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                String nm = entries.nextElement().getName();
                if (isSignatureEntry(nm)) {
                    hasSignatures = true;
                }
                if (LEVEL_RENDERER_ACCESSOR_ENTRY.equals(nm)) {
                    hasDeadAccessor = true;
                    if (!apply) {
                        System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + LEVEL_RENDERER_ACCESSOR_ENTRY);
                        pending++;
                    }
                }
            }
            for (Map.Entry<String, BytePatcher> e : plan.entrySet()) {
                int rc = handleEntry(zf, jarName, e.getKey(), apply, replacements, e.getValue());
                if (rc < 0) {
                    hardError = true;
                } else {
                    pending += rc;
                }
            }
        }

        if (hardError) {
            return -1;
        }
        if (!apply || (replacements.isEmpty() && !hasSignatures && !hasDeadAccessor)) {
            return pending > 0 ? 1 : 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmp3kad.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name) || LEVEL_RENDERER_ACCESSOR_ENTRY.equals(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED || name.endsWith(".jar"));
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + replacements.size() + " classes)");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return pending > 0 ? 1 : 0;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return -1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                    return 0;
                }
                System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                return 1;
            }
            if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return -1;
        }
    }

    // --- 1. Vehicle & AirVortex: strip abstract invokespecial Entity.<add|read>AdditionalSaveData + add hurtServer ---

    private static byte[] patchEntitySaveAndHurt(byte[] bytes, String owner, boolean delegateLegacyHurt) {
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        changed |= stripAbstractEntitySuperCall(cn, "addAdditionalSaveData", ADD_SAVE_DESC);
        changed |= stripAbstractEntitySuperCall(cn, "readAdditionalSaveData", READ_SAVE_DESC);

        if (findMethod(cn, "hurtServer", HURT_SERVER_DESC) == null) {
            if (delegateLegacyHurt) {
                if (findMethod(cn, "hurt", LEGACY_HURT_DESC) == null) {
                    throw new IllegalStateException("Missing legacy hurt(DamageSource, float) on " + owner);
                }
                cn.methods.add(buildDelegateHurtServer(owner));
            } else {
                cn.methods.add(buildFalseHurtServer());
            }
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static boolean stripAbstractEntitySuperCall(ClassNode cn, String methodName, String desc) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + cn.name + "." + methodName + desc);
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        for (int i = 0; i + 2 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 0)
                    && isVar(ops.get(i + 1), Opcodes.ALOAD, 1)
                    && isMethod(ops.get(i + 2), Opcodes.INVOKESPECIAL, ENTITY, methodName, desc)) {
                mn.instructions.remove(ops.get(i));
                mn.instructions.remove(ops.get(i + 1));
                mn.instructions.remove(ops.get(i + 2));
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildDelegateHurtServer(String owner) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "hurtServer", HURT_SERVER_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "hurt", LEGACY_HURT_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 4;
        return mn;
    }

    private static MethodNode buildFalseHurtServer() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "hurtServer", HURT_SERVER_DESC, null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 4;
        return mn;
    }

    // --- 2. VehiclePart: add readAdditionalSaveData, addAdditionalSaveData, hurtServer ---

    private static byte[] patchVehiclePart(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        if (findMethod(cn, "readAdditionalSaveData", READ_SAVE_DESC) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "readAdditionalSaveData", READ_SAVE_DESC, null, null);
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            mn.maxStack = 0;
            mn.maxLocals = 2;
            cn.methods.add(mn);
            changed = true;
        }
        if (findMethod(cn, "addAdditionalSaveData", ADD_SAVE_DESC) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "addAdditionalSaveData", ADD_SAVE_DESC, null, null);
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            mn.maxStack = 0;
            mn.maxLocals = 2;
            cn.methods.add(mn);
            changed = true;
        }
        if (findMethod(cn, "hurtServer", HURT_SERVER_DESC) == null) {
            if (findMethod(cn, "hurt", LEGACY_HURT_DESC) == null) {
                throw new IllegalStateException("Missing VehiclePart.hurt(DamageSource, float)");
            }
            cn.methods.add(buildDelegateHurtServer(VEHICLE_PART));
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 3. CratersBiomeSource: add createResolver(Climate$Sampler)NoiseBiomeResolver ---

    private static byte[] patchCratersBiomeSource(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String createDesc = "(L" + CLIMATE_SAMPLER + ";)L" + NOISE_BIOME_RESOLVER + ";";
        String helperName = "oalgo$resolveNoiseBiome";
        String helperDesc = "(L" + CLIMATE_SAMPLER + ";III)L" + HOLDER + ";";
        boolean changed = false;

        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                CRATERS_BIOME,
                "getNoiseBiome",
                "(IIIL" + CLIMATE_SAMPLER + ";)L" + HOLDER + ";",
                false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 5;
            h.maxLocals = 5;
            cn.methods.add(h);
            changed = true;
        }

        if (findMethod(cn, "createResolver", createDesc) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "createResolver", createDesc, null, null);
            Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory", METAFACTORY_DESC, false);
            Type samType = Type.getMethodType("(III)L" + HOLDER + ";");
            Handle impl = new Handle(Opcodes.H_INVOKESPECIAL, CRATERS_BIOME, helperName, helperDesc, false);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new InvokeDynamicInsnNode(
                "getNoiseBiome",
                "(L" + CRATERS_BIOME + ";L" + CLIMATE_SAMPLER + ";)L" + NOISE_BIOME_RESOLVER + ";",
                bsm,
                samType,
                impl,
                samType));
            mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            mn.maxStack = 2;
            mn.maxLocals = 2;
            cn.methods.add(mn);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 4. OxygenBubbleParticle: add getLayer()SingleQuadParticle$Layer ---

    private static byte[] patchOxygenBubbleParticle(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String desc = "()L" + PARTICLE_LAYER + ";";
        if (findMethod(cn, "getLayer", desc) != null) {
            return null;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "getLayer", desc, null, null);
        mn.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC, PARTICLE_LAYER, "TRANSLUCENT", "L" + PARTICLE_LAYER + ";"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        cn.methods.add(mn);
        return writeClass(cn);
    }

    // --- 5. GUI Widgets ---

    private static byte[] patchConfigurationWidget(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (findMethod(cn, "extractWidgetRenderState", GUI_1ARG_DESC) != null) {
            return null;
        }
        if (findMethod(cn, "renderWidget", GUI_4ARG_DESC) == null) {
            throw new IllegalStateException("Missing ConfigurationWidget.renderWidget(GuiGraphicsExtractor, int, int, float)");
        }
        cn.methods.add(buildGui1ArgTo4ArgBridge("extractWidgetRenderState", CONFIG_WIDGET, "renderWidget"));
        return writeClass(cn);
    }

    private static byte[] patchVolumeButton(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (findMethod(cn, "extractContents", GUI_1ARG_DESC) != null) {
            return null;
        }
        if (findMethod(cn, "renderWidget", GUI_4ARG_DESC) == null) {
            throw new IllegalStateException("Missing VolumeButton.renderWidget(GuiGraphicsExtractor, int, int, float)");
        }
        cn.methods.add(buildGui1ArgTo4ArgBridge("extractContents", VOLUME_BUTTON, "renderWidget"));
        return writeClass(cn);
    }

    private static MethodNode buildGui1ArgTo4ArgBridge(String newName, String owner, String targetMethod) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, newName, GUI_1ARG_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "mouseX", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "mouseY", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "partialTicks", "()F", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, targetMethod, GUI_4ARG_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 2;
        return mn;
    }

    private static byte[] patchFlagUrlButton(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (findMethod(cn, "extractContents", GUI_1ARG_DESC) != null) {
            return null;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "extractContents", GUI_1ARG_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, ABSTRACT_BUTTON, "extractDefaultSprite", GUI_1ARG_DESC, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC, HOVERED_TEXT_EFFECTS, "NONE", "L" + HOVERED_TEXT_EFFECTS + ";"));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            GUI_EXTRACTOR,
            "textRendererForWidget",
            "(L" + ABSTRACT_WIDGET + ";L" + HOVERED_TEXT_EFFECTS + ";)L" + ACTIVE_TEXT_COLLECTOR + ";",
            false));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            ABSTRACT_BUTTON,
            "extractDefaultLabel",
            "(L" + ACTIVE_TEXT_COLLECTOR + ";)V",
            false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 4;
        mn.maxLocals = 2;
        cn.methods.add(mn);
        return writeClass(cn);
    }

    // --- 6. SulfurCreeperChargeFeatureRenderer: add isPowered(EntityRenderState)Z ---

    private static byte[] patchSulfurCreeperLayer(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String desc = "(L" + ENTITY_RENDER_STATE + ";)Z";
        if (findMethod(cn, "isPowered", desc) != null) {
            return null;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "isPowered", desc, null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 2;
        cn.methods.add(mn);
        return writeClass(cn);
    }

    // --- 7. Vehicle Renderers (RocketRenderer, RoverRenderer, LanderRenderer) ---

    private static byte[] patchVehicleRenderer(byte[] bytes, String owner, boolean staticTextureField) {
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        String createDesc = "()L" + ENTITY_RENDER_STATE + ";";
        if (findMethod(cn, "createRenderState", createDesc) == null) {
            cn.methods.add(buildCreateRenderState(ENTITY_RENDER_STATE));
            changed = true;
        }

        String submitDesc =
            "(L" + ENTITY_RENDER_STATE + ";L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";L" + CAMERA_RENDER_STATE + ";)V";
        if (findMethod(cn, "submit", submitDesc) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "submit", submitDesc, null, null);
            InsnList ins = mn.instructions;

            // super.submit(state, poseStack, collector, camera);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ENTITY_RENDERER, "submit", submitDesc, false));

            // poseStack.pushPose();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));

            // poseStack.translate(0.0F, 1.5F, 0.0F);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new InsnNode(Opcodes.FCONST_0));
            ins.add(new LdcInsnNode(1.5F));
            ins.add(new InsnNode(Opcodes.FCONST_0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "translate", "(FFF)V", false));

            // poseStack.scale(-1.0F, -1.0F, 1.0F);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new LdcInsnNode(-1.0F));
            ins.add(new LdcInsnNode(-1.0F));
            ins.add(new InsnNode(Opcodes.FCONST_1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "scale", "(FFF)V", false));

            // collector.submitModel(this.model, state, poseStack, this.model.renderType(tex),
            //                       state.lightCoords, OverlayTexture.NO_OVERLAY, state.outlineColor);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "model", "L" + ENTITY_MODEL + ";"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "model", "L" + ENTITY_MODEL + ";"));
            if (staticTextureField) {
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "TEXTURE", "L" + IDENTIFIER + ";"));
            } else {
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "texture", "L" + IDENTIFIER + ";"));
            }
            ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                ENTITY_MODEL,
                "renderType",
                "(L" + IDENTIFIER + ";)L" + RENDER_TYPE + ";",
                false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY_RENDER_STATE, "lightCoords", "I"));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY_RENDER_STATE, "outlineColor", "I"));
            ins.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                SUBMIT_COLLECTOR,
                "submitModel",
                "(Lnet/minecraft/client/model/Model;Ljava/lang/Object;L" + POSE_STACK + ";L" + RENDER_TYPE + ";III)V",
                true));

            // poseStack.popPose();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
            ins.add(new InsnNode(Opcodes.RETURN));

            mn.maxStack = 9;
            mn.maxLocals = 5;
            cn.methods.add(mn);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 8. 12 Mob Renderers ---

    private static byte[] patchMobRenderer(byte[] bytes, String owner, String stateClass) {
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        String createDesc = "()L" + ENTITY_RENDER_STATE + ";";
        if (findMethod(cn, "createRenderState", createDesc) == null) {
            cn.methods.add(buildCreateRenderState(stateClass));
            changed = true;
        }

        String texDesc = "(L" + LIVING_RENDER_STATE + ";)L" + IDENTIFIER + ";";
        if (findMethod(cn, "getTextureLocation", texDesc) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getTextureLocation", texDesc, null, null);
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "TEXTURE", "L" + IDENTIFIER + ";"));
            mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            mn.maxStack = 1;
            mn.maxLocals = 2;
            cn.methods.add(mn);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static MethodNode buildCreateRenderState(String stateClass) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC, "createRenderState", "()L" + ENTITY_RENDER_STATE + ";", null, null);
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, stateClass));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, stateClass, "<init>", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 1;
        return mn;
    }

    // --- 9. Direct-EntityModel constructors: pass baked ModelPart (aload_1) instead of emptyModelPart() ---

    private static byte[] patchModelRootCtor(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String ctorDesc = "(L" + MODEL_PART + ";)V";
        MethodNode ctor = findMethod(cn, "<init>", ctorDesc);
        if (ctor == null) {
            throw new IllegalStateException("Missing <init>(ModelPart) on " + cn.name);
        }
        List<AbstractInsnNode> ops = realInsns(ctor.instructions);
        for (int i = 0; i + 2 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 0)
                    && isMethod(ops.get(i + 1), Opcodes.INVOKESTATIC, PASS38_CLIENT, "emptyModelPart", "()L" + MODEL_PART + ";")
                    && isMethod(ops.get(i + 2), Opcodes.INVOKESPECIAL, ENTITY_MODEL, "<init>", ctorDesc)) {
                ctor.instructions.set(ops.get(i + 1), new VarInsnNode(Opcodes.ALOAD, 1));
                return writeClass(cn);
            }
        }
        // Check already patched form: aload_0, aload_1, invokespecial EntityModel.<init>(ModelPart)
        for (int i = 0; i + 2 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 0)
                    && isVar(ops.get(i + 1), Opcodes.ALOAD, 1)
                    && isMethod(ops.get(i + 2), Opcodes.INVOKESPECIAL, ENTITY_MODEL, "<init>", ctorDesc)) {
                return null;
            }
        }
        throw new IllegalStateException("Unexpected EntityModel.<init> pattern on " + cn.name);
    }

    // --- 10. Remove unregistered LevelRendererAccessor refs in ModSkyRenderer & DimensionRenderingUtils ---

    private static boolean referencesLevelRendererAccessor(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && LEVEL_RENDERER_ACCESSOR.equals(ti.desc)) {
                return true;
            }
            if (n instanceof MethodInsnNode mi && LEVEL_RENDERER_ACCESSOR.equals(mi.owner)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchModSkyRenderer(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        MethodNode inFog = findMethod(cn, "inFog", "(L" + CAMERA + ";)Z");
        if (inFog == null) {
            throw new IllegalStateException("Missing ModSkyRenderer.inFog(Camera)");
        }
        if (referencesLevelRendererAccessor(inFog)) {
            InsnList ins = new InsnList();
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAMERA, "getFogType", "()L" + FOG_TYPE + ";", false));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG_TYPE, "POWDER_SNOW", "L" + FOG_TYPE + ";"));
            ins.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG_TYPE, "LAVA", "L" + FOG_TYPE + ";"));
            ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            ins.add(lTrue);
            ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] {FOG_TYPE}, 0, null));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new InsnNode(Opcodes.IRETURN));
            ins.add(lFalse);
            ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new InsnNode(Opcodes.IRETURN));
            inFog.instructions = ins;
            inFog.tryCatchBlocks = new ArrayList<>();
            inFog.localVariables = null;
            inFog.visibleLocalVariableAnnotations = null;
            inFog.invisibleLocalVariableAnnotations = null;
            inFog.maxStack = 2;
            inFog.maxLocals = 3;
            changed = true;
        }

        MethodNode renderSky = findMethod(
            cn,
            "renderSky",
            "(Learth/terrarium/adastra/compat264/ClientCompat$Tesselator;L"
                + CLIENT_LEVEL
                + ";FL"
                + POSE_STACK
                + ";Lorg/joml/Matrix4f;)V");
        if (renderSky == null) {
            throw new IllegalStateException("Missing ModSkyRenderer.renderSky(...)");
        }
        if (referencesLevelRendererAccessor(renderSky)) {
            List<AbstractInsnNode> ops = realInsns(renderSky.instructions);
            boolean replaced = false;
            for (int i = 0; i + 3 < ops.size(); i++) {
                if (isMethod(ops.get(i), Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";")
                        && ops.get(i + 1) instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && MINECRAFT.equals(fi.owner)
                        && "levelRenderer".equals(fi.name)
                        && ("L" + LEVEL_RENDERER + ";").equals(fi.desc)
                        && ops.get(i + 2) instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.CHECKCAST
                        && LEVEL_RENDERER_ACCESSOR.equals(ti.desc)
                        && isMethod(
                            ops.get(i + 3),
                            Opcodes.INVOKEINTERFACE,
                            LEVEL_RENDERER_ACCESSOR,
                            "getSkyBuffer",
                            "()L" + CLIENT_COMPAT_VB + ";")) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, CLIENT_COMPAT_VB));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new InsnNode(Opcodes.ACONST_NULL));
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKESPECIAL, CLIENT_COMPAT_VB, "<init>", "(L" + CLIENT_COMPAT_VU + ";)V", false));
                    renderSky.instructions.insertBefore(ops.get(i), rep);
                    renderSky.instructions.remove(ops.get(i));
                    renderSky.instructions.remove(ops.get(i + 1));
                    renderSky.instructions.remove(ops.get(i + 2));
                    renderSky.instructions.remove(ops.get(i + 3));
                    replaced = true;
                    break;
                }
            }
            if (!replaced) {
                throw new IllegalStateException("Unexpected LevelRendererAccessor.getSkyBuffer sequence in ModSkyRenderer.renderSky");
            }
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static byte[] patchDimensionRenderingUtils(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode getTicks = findMethod(cn, "getTicks", "()I");
        if (getTicks == null) {
            throw new IllegalStateException("Missing DimensionRenderingUtils.getTicks()");
        }
        if (!referencesLevelRendererAccessor(getTicks)) {
            return null;
        }
        InsnList ins = new InsnList();
        LabelNode lNull = new LabelNode();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getDefaultClockTime", "()J", false));
        ins.add(new InsnNode(Opcodes.L2I));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] {CLIENT_LEVEL}, 0, null));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        getTicks.instructions = ins;
        getTicks.tryCatchBlocks = new ArrayList<>();
        getTicks.localVariables = null;
        getTicks.visibleLocalVariableAnnotations = null;
        getTicks.invisibleLocalVariableAnnotations = null;
        getTicks.maxStack = 2;
        getTicks.maxLocals = 1;
        return writeClass(cn);
    }

    // --- Helpers ---

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_jdk_executable(name: str, extra_fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    for cand in extra_fallbacks:
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-*/bin/{exe}"), reverse=True):
                    if cand.is_file():
                        return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable(
        "javac",
        [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"],
    )
    java_bin = find_jdk_executable(
        "java",
        [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p3k_adastra_") as tmp:
        src = Path(tmp) / "SwarmP3kAdAstraPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return 2
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmP3kAdAstraPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="p3k (MC 26.4) Ad Astra AbstractMethodError patcher (46 hits + model roots)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 2

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        rc_zip = check_archives(jars)
        if rc_zip != 0:
            return 2
        print(f"p3k Ad Astra --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    if rc_asm == 2:
        return 2
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
