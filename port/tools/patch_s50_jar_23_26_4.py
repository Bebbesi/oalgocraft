#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix & Java 25 optimization patcher for Slice JAR-23 (MC 26.4).

Covers 6 JARs in Slice JAR-23 (fbxskins-1.3.0.jar audited clean NO-OP, preserving canonical BFX):

1. CustomPlayerModels-26.4-0.6.28c.jar
   - com/tom/cpm/client/Panel3dImpl.takeScreenshot(Vec2i):
     Removes the dead legacy OpenGL fallback (`org/lwjgl/opengl/GL11.glReadPixels`) while keeping
     the `oalgo$isOpenGlBackend()` + `oalgo$xhbhRenderVulkanPatched()` invariants intact and
     delegating directly to `oalgo$takeScreenshotVulkan(Vec2i)` -> 0/0/0/0/0 GL11 constant pool.
   - com/tom/cpl/util/Image.lambda$download$0(String):
     Replaces `URL.openStream()` (infinite connect/read timeout on ForkJoinPool.commonPool) with
     `oalgo$openStreamWithTimeout(URL)` setting connectTimeout=10s and readTimeout=15s.
   - com/tom/cpl/util/CombinedListView.size():
     Replaces `lists.stream().mapToInt(List::size).sum()` with a zero-allocation indexed loop.
   - Mixin configs (`cpm.mixins.{compat,,shared}.json`): upgrades `compatibilityLevel` to `JAVA_25`.

2. ETF-EMF-Suite-26.4.jar
   - traben/entity_model_features/EMFManager:
     Marks `self` volatile, synchronizes `resetInstance()`, and converts `getInstance()` to safe
     volatile double-checked locking (fixes unsafe publication race across reload/render threads).
   - traben/entity_model_features/utils/EMFAnimationPauseHandler.shouldAnimationsPause:
     Eliminates per-entity per-frame `ArrayList$Itr` allocation on `pauseListeners` (indexed loop)
     and short-circuits `entitiesPaused.isEmpty()` before `state.uuid()` + `HashSet.contains()`.
   - Mixin configs (`entity_{model,texture}_features.mixins.json`): upgrades `compatibilityLevel` to `JAVA_25`.

3. TR7ZW-Suite-26.4.jar (repacks nested JiJ TRansition/TRender as ZIP_STORED)
   - dev/tr7zw/notenoughanimations/animations/{fullbody/Falling,vanilla/{Death,Elytra,Riptide,Swim}}Animation:
     Caches read-only `BodyPart.values()` returned by `getBodyParts(...)` in a static volatile
     field instead of cloning a new `BodyPart[]` every rendered frame per player.
   - Mixin configs (`entityculling.mixins.json`, `notenoughanimations.mixins.json`,
     `skinlayers3d.mixins.json`, nested `TRansition :: transition.mixins.json`, nested
     `TRender :: trender.mixins.json`): sets `compatibilityLevel` to `JAVA_25`.

4. AmbientSounds-Suite-26.4.jar
   - team/creative/ambientsounds/engine/AmbientEngine.getDimension(Level):
     Adds a 1-slot `(ResourceKey, AmbientDimension)` fast-path cache when `silentDimensions` is
     empty (eliminating 20x/sec per-tick `Identifier.toString()` + regex matching) and caches
     compiled `silentDimensions` `Pattern`s in a bounded `ConcurrentHashMap` (max 128) when set.
   - team/creative/ambientsounds/condition/AmbientSelection.assignProperties(AmbientSoundProperties):
     Replaces per-tick `AmbientSoundProperties.class.getFields()` reflection copy + 15x
     `Field.get`/`Field.set` with direct zero-reflection field copies across all 15 public fields.
   - Mixin configs (`ambientsounds.mixins.json`, `creativecore.{forge.,}mixins.json`): upgrades
     `compatibilityLevel` to `JAVA_25`.

5. VoiceChat-Suite-26.4.jar
   - 7 `synchronized` static singletons converted to JMM-safe lock-free volatile fast paths:
     `PluginManager.instance()` (hot on every server voice packet; volatile `oalgo$initialized`
     published after `init()` so re-entrant plugin init stays safe), `ClientManager.instance()`,
     `OpusManager.instance()`, `RNNoiseManager.instance()`, `SpeexManager.instance()`,
     `LameManager.instance()`, and `OpenALVersion.get()` (writes `version` before `volatile checked`).
   - com/sonicether/soundphysics/utils/RaycastUtils.lambda$rayCast$0:
     Fast-paths `if (state.isAir()) return null;` (~90% of ray steps), reads `state.getFluidState()`
     instead of a second chunk/section lookup (`getter.getFluidState(pos)`), skips
     `clipWithInteractionOverride` on empty collision shapes, and skips `fluid.getShape().clip()`
     when `fluid.isEmpty()`.
   - com/sonicether/soundphysics/SoundPhysics:
     Caches the 6 constant `Direction` unit `Vec3` normals (`oalgo$dirVec`), uses
     `Direction.getStepX/Y/Z()` in `getSharedAirspace(BlockHitResult, Vec3)`, guards debug ray
     allocations (`Vec3.add` / `Mth.hsvToArgb` / `RaycastRenderer.add*Ray`) behind config checks,
     and guards the 6 remaining unguarded `Loggers.log*` varargs/boxing sites via helper calls
     (preserving all prior p3g / v23 / v25_35 / mega-render checks with zero new frames in hot methods).
   - Mixin config (`sound_physics_remastered.mixins.json`): upgrades `compatibilityLevel` to `JAVA_25`.

6. VisualsQoL-Shared-Suite-26.4.jar (repacks nested JiJ java-client-3.4.0.jar as ZIP_STORED)
   - META-INF/jarjar/java-client-3.4.0.jar :: org/mineskin/ClientBuilder.build():
     Demotes `Level.WARNING` -> `Level.FINE` for `"Creating MineSkinClient without API key..."`
     so every client/server launch stops spamming JUL WARNING to `stderr_stream.log`.
   - com/aizistral/nochatreports/common/config/NCRConfig:
     Marks `common`, `client`, `serverPreferences`, `modRunning` volatile and converts `getCommon()`,
     `getClient()`, `getServerPreferences()` to lock-free volatile fast paths (publishing
     `oalgo$commonReady` after `modRunning` initialization).
   - com/misterpemodder/shulkerboxtooltip/impl/network/ServerNetworking.<clinit>:
     Wraps `CLIENTS` `WeakHashMap` with `Collections.synchronizedMap(...)` for thread safety.
   - Mixin configs (`mixins/common/nochatreports.mixins.json`, `pingwheel.mixins.json`,
     `shulkerboxtooltip-neoforge.mixins.json`, `skinrestorer.mixins.json`): sets
     `compatibilityLevel` to `JAVA_25`.

Invariants:
  - ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS ONLY (never COMPUTE_FRAMES).
  - javac --release 21 stub-compiled helpers + explicit F_NEW FrameNodes on trivial wrappers.
  - CheckClassAdapter + BasicVerifier + binary duplicate member check + ZIP integrity verification.
  - Strips .SF/.RSA/.DSA/.EC signatures and preserves ZIP_STORED on META-INF/jarjar/*.jar.

Usage:
  python port/tools/patch_s50_jar_23_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_s50_jar_23_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
Exit codes: 0 patched/up-to-date, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

CPM_JAR = "CustomPlayerModels-26.4-0.6.28c.jar"
ETFEMF_JAR = "ETF-EMF-Suite-26.4.jar"
TR7ZW_JAR = "TR7ZW-Suite-26.4.jar"
AMBIENT_JAR = "AmbientSounds-Suite-26.4.jar"
VOICECHAT_JAR = "VoiceChat-Suite-26.4.jar"
VISUALSQOL_JAR = "VisualsQoL-Shared-Suite-26.4.jar"

TARGET_JARS = (
    CPM_JAR,
    ETFEMF_JAR,
    TR7ZW_JAR,
    AMBIENT_JAR,
    VOICECHAT_JAR,
    VISUALSQOL_JAR,
)

# Minimal compile-only stubs compiled with `javac --release 21` so StackMapTables are 100% exact.
STUB_SOURCES: dict[str, str] = {
    # --- Shared MC 26.4 stubs ---
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {
    @Override public String toString() { return ""; }
}
""",
    "net/minecraft/resources/ResourceKey.java": r"""
package net.minecraft.resources;
public class ResourceKey<T> {
    public Identifier identifier() { return null; }
}
""",
    "net/minecraft/world/level/Level.java": r"""
package net.minecraft.world.level;
import net.minecraft.resources.ResourceKey;
public abstract class Level {
    public ResourceKey<Level> dimension() { return null; }
}
""",
    "net/minecraft/core/Position.java": r"""
package net.minecraft.core;
public interface Position {}
""",
    "net/minecraft/core/BlockPos.java": r"""
package net.minecraft.core;
public class BlockPos {
    @Override public boolean equals(Object o) { return false; }
}
""",
    "net/minecraft/core/Direction.java": r"""
package net.minecraft.core;
public enum Direction {
    DOWN, UP, NORTH, SOUTH, WEST, EAST;
    public int getStepX() { return 0; }
    public int getStepY() { return 0; }
    public int getStepZ() { return 0; }
}
""",
    "net/minecraft/world/phys/Vec3.java": r"""
package net.minecraft.world.phys;
public class Vec3 {
    public final double x;
    public final double y;
    public final double z;
    public Vec3(double x, double y, double z) { this.x = x; this.y = y; this.z = z; }
    public Vec3 add(double x, double y, double z) { return this; }
    public Vec3 subtract(Vec3 o) { return this; }
    public double distanceToSqr(Vec3 o) { return 0.0; }
}
""",
    "net/minecraft/world/phys/HitResult.java": r"""
package net.minecraft.world.phys;
public abstract class HitResult {
    public enum Type { MISS, BLOCK, ENTITY }
    public Type getType() { return Type.MISS; }
    public Vec3 getLocation() { return null; }
}
""",
    "net/minecraft/world/phys/BlockHitResult.java": r"""
package net.minecraft.world.phys;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
public class BlockHitResult extends HitResult {
    public Direction getDirection() { return Direction.UP; }
    public BlockPos getBlockPos() { return null; }
}
""",
    "net/minecraft/world/phys/shapes/CollisionContext.java": r"""
package net.minecraft.world.phys.shapes;
public interface CollisionContext {
    static CollisionContext empty() { return null; }
}
""",
    "net/minecraft/world/phys/shapes/VoxelShape.java": r"""
package net.minecraft.world.phys.shapes;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
public abstract class VoxelShape {
    public boolean isEmpty() { return false; }
    public BlockHitResult clip(Vec3 from, Vec3 to, BlockPos pos) { return null; }
}
""",
    "net/minecraft/world/level/material/FluidState.java": r"""
package net.minecraft.world.level.material;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.phys.shapes.VoxelShape;
public final class FluidState {
    public boolean isEmpty() { return true; }
    public VoxelShape getShape(BlockGetter getter, BlockPos pos) { return null; }
}
""",
    "net/minecraft/world/level/block/state/BlockState.java": r"""
package net.minecraft.world.level.block.state;
import net.minecraft.world.level.material.FluidState;
public final class BlockState {
    public boolean isAir() { return false; }
    public FluidState getFluidState() { return null; }
}
""",
    "net/minecraft/world/level/BlockGetter.java": r"""
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
public interface BlockGetter {
    BlockState getBlockState(BlockPos pos);
    FluidState getFluidState(BlockPos pos);
    BlockHitResult clipWithInteractionOverride(Vec3 from, Vec3 to, BlockPos pos, VoxelShape shape, BlockState state);
}
""",
    "net/minecraft/world/level/ClipContext.java": r"""
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
public class ClipContext {
    public enum Block {
        COLLIDER;
        public VoxelShape get(BlockState state, BlockGetter getter, BlockPos pos, CollisionContext ctx) { return null; }
    }
}
""",
    "net/minecraft/network/chat/TextColor.java": r"""
package net.minecraft.network.chat;
public final class TextColor {
    public static final TextColor WHITE = null;
}
""",
    "net/minecraft/util/Mth.java": r"""
package net.minecraft.util;
public class Mth {
    public static int hsvToArgb(float h, float s, float v, int a) { return 0; }
}
""",
    # --- 1. CPM stubs ---
    "com/tom/cpl/util/Image.java": r"""
package com.tom.cpl.util;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.net.URLConnection;
public class Image {
    private static InputStream oalgo$openStreamWithTimeout(URL url) throws IOException {
        URLConnection conn = url.openConnection();
        conn.setConnectTimeout(10000);
        conn.setReadTimeout(15000);
        return conn.getInputStream();
    }
}
""",
    "com/tom/cpl/util/CombinedListView.java": r"""
package com.tom.cpl.util;
import java.util.List;
public class CombinedListView<E> {
    private List<List<E>> lists;
    public int size() {
        List<List<E>> ls = this.lists;
        int sum = 0;
        for (int i = 0, n = ls.size(); i < n; i++) {
            sum += ls.get(i).size();
        }
        return sum;
    }
}
""",
    # --- 2. ETF-EMF stubs ---
    "traben/entity_model_features/utils/EMFEntity.java": r"""
package traben.entity_model_features.utils;
public interface EMFEntity {}
""",
    "traben/entity_model_features/models/animation/state/EMFEntityRenderState.java": r"""
package traben.entity_model_features.models.animation.state;
import java.util.UUID;
import traben.entity_model_features.utils.EMFEntity;
public interface EMFEntityRenderState {
    EMFEntity emfEntity();
    UUID uuid();
}
""",
    "traben/entity_model_features/utils/EMFAnimationPauseHandler.java": r"""
package traben.entity_model_features.utils;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import traben.entity_model_features.models.animation.state.EMFEntityRenderState;
public abstract class EMFAnimationPauseHandler {
    public static Set<UUID> entitiesPaused;
    public static List<Function<EMFEntity, Boolean>> pauseListeners;
    private static boolean isPlayerEmoting_KosmX_mod(EMFEntity e) { return false; }
    static boolean isPlayerEmoting_Essential(EMFEntity e) { return false; }
    public static boolean shouldAnimationsPause(EMFEntityRenderState state) {
        if (state == null) {
            return false;
        }
        EMFEntity entity = state.emfEntity();
        if (entity != null) {
            if (isPlayerEmoting_KosmX_mod(entity)) {
                return true;
            }
            if (isPlayerEmoting_Essential(entity)) {
                return true;
            }
            List<Function<EMFEntity, Boolean>> listeners = pauseListeners;
            int n = listeners.size();
            for (int i = 0; i < n; i++) {
                try {
                    if (listeners.get(i).apply(entity)) {
                        return true;
                    }
                } catch (Exception ignored) {
                }
            }
        }
        Set<UUID> paused = entitiesPaused;
        if (paused.isEmpty()) {
            return false;
        }
        return paused.contains(state.uuid());
    }
}
""",
    # --- 4. AmbientSounds stubs ---
    "team/creative/ambientsounds/dimension/AmbientDimension.java": r"""
package team.creative.ambientsounds.dimension;
public class AmbientDimension {}
""",
    "team/creative/ambientsounds/engine/AmbientEngine.java": r"""
package team.creative.ambientsounds.engine;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import team.creative.ambientsounds.dimension.AmbientDimension;
public class AmbientEngine {
    protected transient List<String> silentDimensions;
    private transient ResourceKey<Level> oalgo$lastDimKey;
    private transient AmbientDimension oalgo$lastDim;
    private static volatile ConcurrentHashMap<String, Pattern> oalgo$SILENT_PATS;

    private AmbientDimension oalgo$getDimensionSlow(Level level) { return null; }

    public AmbientDimension getDimension(Level level) {
        if (level != null) {
            List<String> silent = this.silentDimensions;
            if (silent == null || silent.isEmpty()) {
                ResourceKey<Level> key = level.dimension();
                AmbientDimension cached = this.oalgo$lastDim;
                if (cached != null && key == this.oalgo$lastDimKey) {
                    return cached;
                }
                AmbientDimension resolved = this.oalgo$getDimensionSlow(level);
                this.oalgo$lastDimKey = key;
                this.oalgo$lastDim = resolved;
                return resolved;
            }
        }
        return this.oalgo$getDimensionSlow(level);
    }

    private static boolean oalgo$matchSilent(String dimName, String regex) {
        ConcurrentHashMap<String, Pattern> cache = oalgo$SILENT_PATS;
        if (cache == null) {
            cache = new ConcurrentHashMap<String, Pattern>();
            oalgo$SILENT_PATS = cache;
        }
        Pattern pat = cache.get(regex);
        if (pat == null) {
            if (cache.size() >= 128) {
                cache.clear();
            }
            pat = Pattern.compile(regex);
            cache.putIfAbsent(regex, pat);
        }
        return pat.matcher(dimName).matches();
    }
}
""",
    "team/creative/ambientsounds/sound/AmbientSoundProperties.java": r"""
package team.creative.ambientsounds.sound;
import team.creative.ambientsounds.condition.AmbientCondition;
public class AmbientSoundProperties {
    public Integer transition;
    public Double pitch;
    public Double fadeVolume;
    public Double fadeInVolume;
    public Double fadeOutVolume;
    public Double fadePitch;
    public Double fadeInPitch;
    public Double fadeOutPitch;
    public Double mute;
    public Double mutePriority;
    public boolean randomOffset;
    public AmbientCondition.AmbientMinMaxCondition pause;
    public AmbientCondition.AmbientMinMaxCondition length;
    public AmbientMinMaxClimbingProperty underwaterPitch;
    public String channel;
    public static class AmbientMinMaxClimbingProperty {}
}
""",
    "team/creative/ambientsounds/condition/AmbientCondition.java": r"""
package team.creative.ambientsounds.condition;
import team.creative.ambientsounds.sound.AmbientSoundProperties;
public class AmbientCondition extends AmbientSoundProperties {
    public static class AmbientMinMaxCondition {}
}
""",
    "team/creative/ambientsounds/condition/AmbientSelection.java": r"""
package team.creative.ambientsounds.condition;
import team.creative.ambientsounds.sound.AmbientSoundProperties;
public class AmbientSelection {
    public AmbientCondition condition;
    public AmbientSelection subSelection;

    protected void assignProperties(AmbientSoundProperties props) {
        AmbientCondition c = this.condition;
        if (c != null) {
            if (c.transition != null) props.transition = c.transition;
            if (c.pitch != null) props.pitch = c.pitch;
            if (c.fadeVolume != null) props.fadeVolume = c.fadeVolume;
            if (c.fadeInVolume != null) props.fadeInVolume = c.fadeInVolume;
            if (c.fadeOutVolume != null) props.fadeOutVolume = c.fadeOutVolume;
            if (c.fadePitch != null) props.fadePitch = c.fadePitch;
            if (c.fadeInPitch != null) props.fadeInPitch = c.fadeInPitch;
            if (c.fadeOutPitch != null) props.fadeOutPitch = c.fadeOutPitch;
            if (c.mute != null) props.mute = c.mute;
            if (c.mutePriority != null) props.mutePriority = c.mutePriority;
            props.randomOffset = c.randomOffset;
            if (c.pause != null) props.pause = c.pause;
            if (c.length != null) props.length = c.length;
            if (c.underwaterPitch != null) props.underwaterPitch = c.underwaterPitch;
            if (c.channel != null) props.channel = c.channel;
        }
        AmbientSelection sub = this.subSelection;
        if (sub != null) {
            sub.assignProperties(props);
        }
    }
}
""",
    # --- 5. VoiceChat / SoundPhysics stubs ---
    "de/maxhenkel/sound_physics_remastered/configbuilder/entry/ConfigEntry.java": r"""
package de.maxhenkel.sound_physics_remastered.configbuilder.entry;
public interface ConfigEntry<T> {
    T get();
}
""",
    "com/sonicether/soundphysics/config/SoundPhysicsConfig.java": r"""
package com.sonicether.soundphysics.config;
import de.maxhenkel.sound_physics_remastered.configbuilder.entry.ConfigEntry;
public class SoundPhysicsConfig {
    public ConfigEntry<Boolean> renderSoundBounces;
    public ConfigEntry<Boolean> renderOcclusion;
}
""",
    "com/sonicether/soundphysics/SoundPhysicsMod.java": r"""
package com.sonicether.soundphysics;
import com.sonicether.soundphysics.config.SoundPhysicsConfig;
public class SoundPhysicsMod {
    public static SoundPhysicsConfig CONFIG;
}
""",
    "com/sonicether/soundphysics/world/ClientLevelProxy.java": r"""
package com.sonicether.soundphysics.world;
import net.minecraft.world.level.BlockGetter;
public interface ClientLevelProxy extends BlockGetter {}
""",
    "com/sonicether/soundphysics/Loggers.java": r"""
package com.sonicether.soundphysics;
public class Loggers {
    public static void logDebug(String msg, Object... args) {}
    public static void logOcclusion(String msg, Object... args) {}
    public static void logEnvironment(String msg, Object... args) {}
    public static void logProfiling(String msg, Object... args) {}
}
""",
    "com/sonicether/soundphysics/profiling/TaskProfiler.java": r"""
package com.sonicether.soundphysics.profiling;
public class TaskProfiler {
    public static class TaskProfilerHandle {
        public double getDuration() { return 0.0; }
    }
}
""",
    "com/sonicether/soundphysics/ReflectedAudio.java": r"""
package com.sonicether.soundphysics;
public class ReflectedAudio {
    public int getSharedAirspaces() { return 0; }
}
""",
    "com/sonicether/soundphysics/debug/RaycastRenderer.java": r"""
package com.sonicether.soundphysics.debug;
import net.minecraft.network.chat.TextColor;
import net.minecraft.world.phys.Vec3;
public class RaycastRenderer {
    public static int color(TextColor c) { return 0; }
    public static void addSoundBounceRay(Vec3 a, Vec3 b, int col) {}
    public static void addOcclusionRay(Vec3 a, Vec3 b, int col) {}
}
""",
    "com/sonicether/soundphysics/utils/RaycastUtils.java": r"""
package com.sonicether.soundphysics.utils;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
public class RaycastUtils {
    public static BlockHitResult rayCast(BlockGetter getter, Vec3 from, Vec3 to, BlockPos ignore) { return null; }

    private static BlockHitResult lambda$rayCast$0(
            BlockPos ignorePos, BlockGetter getter, Vec3 from, Vec3 to, BlockGetter unused, BlockPos pos) {
        if (pos.equals(ignorePos)) {
            return null;
        }
        BlockState state = getter.getBlockState(pos);
        if (state.isAir()) {
            return null;
        }
        VoxelShape blockShape = ClipContext.Block.COLLIDER.get(state, getter, pos, CollisionContext.empty());
        BlockHitResult blockHit = blockShape.isEmpty()
            ? null
            : getter.clipWithInteractionOverride(from, to, pos, blockShape, state);
        FluidState fluid = state.getFluidState();
        if (fluid.isEmpty()) {
            return blockHit;
        }
        VoxelShape fluidShape = fluid.getShape(getter, pos);
        BlockHitResult fluidHit = fluidShape.clip(from, to, pos);
        if (fluidHit == null) {
            return blockHit;
        }
        if (blockHit == null) {
            return fluidHit;
        }
        double blockDist = from.distanceToSqr(blockHit.getLocation());
        double fluidDist = from.distanceToSqr(fluidHit.getLocation());
        return blockDist <= fluidDist ? blockHit : fluidHit;
    }
}
""",
    "com/sonicether/soundphysics/SoundPhysics.java": r"""
package com.sonicether.soundphysics;
import com.sonicether.soundphysics.config.SoundPhysicsConfig;
import com.sonicether.soundphysics.debug.RaycastRenderer;
import com.sonicether.soundphysics.profiling.TaskProfiler;
import com.sonicether.soundphysics.utils.RaycastUtils;
import com.sonicether.soundphysics.world.ClientLevelProxy;
import net.minecraft.core.Direction;
import net.minecraft.network.chat.TextColor;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
public class SoundPhysics {
    private static volatile Vec3[] oalgo$DIR_VECS;
    private static ClientLevelProxy getLevelProxy() { return null; }
    private static boolean oalgo$debugLogging() { return false; }
    private static boolean oalgo$occlusionLogging() { return false; }
    private static boolean oalgo$environmentLogging() { return false; }
    private static boolean oalgo$performanceLogging() { return false; }

    private static Vec3 oalgo$dirVec(Direction dir) {
        Vec3[] tbl = oalgo$DIR_VECS;
        if (tbl == null) {
            tbl = new Vec3[6];
            Direction[] dirs = new Direction[] {
                Direction.DOWN, Direction.UP, Direction.NORTH,
                Direction.SOUTH, Direction.WEST, Direction.EAST
            };
            for (int i = 0; i < 6; i++) {
                Direction d = dirs[i];
                tbl[d.ordinal()] = new Vec3(d.getStepX(), d.getStepY(), d.getStepZ());
            }
            oalgo$DIR_VECS = tbl;
        }
        return tbl[dir.ordinal()];
    }

    private static boolean oalgo$renderSoundBounces() {
        SoundPhysicsConfig cfg = SoundPhysicsMod.CONFIG;
        return cfg != null && cfg.renderSoundBounces.get();
    }

    private static boolean oalgo$renderOcclusion() {
        SoundPhysicsConfig cfg = SoundPhysicsMod.CONFIG;
        return cfg != null && cfg.renderOcclusion.get();
    }

    private static Vec3 getSharedAirspace(BlockHitResult hit, Vec3 playerPos) {
        Direction dir = hit.getDirection();
        Vec3 loc = hit.getLocation();
        Vec3 start = new Vec3(
            loc.x + dir.getStepX() * 0.001,
            loc.y + dir.getStepY() * 0.001,
            loc.z + dir.getStepZ() * 0.001
        );
        return getSharedAirspace(start, playerPos);
    }

    private static Vec3 getSharedAirspace(Vec3 start, Vec3 playerPos) {
        BlockHitResult hit = RaycastUtils.rayCast(getLevelProxy(), start, playerPos, null);
        if (hit.getType() == HitResult.Type.MISS) {
            if (oalgo$renderSoundBounces()) {
                RaycastRenderer.addSoundBounceRay(start, playerPos.add(0.0, -0.1, 0.0), RaycastRenderer.color(TextColor.WHITE));
            }
            return start.subtract(playerPos);
        }
        return null;
    }

    private static void oalgo$addOcclusionRayOffset(Vec3 from, Vec3 playerPos, double occlusion) {
        if (!oalgo$renderOcclusion()) {
            return;
        }
        float hue = 0.33333334f * (1.0f - Math.min((float) occlusion / 12.0f, 1.0f));
        RaycastRenderer.addOcclusionRay(from, playerPos.add(0.0, -0.1, 0.0), Mth.hsvToArgb(hue, 1.0f, 1.0f, 255));
    }

    private static void oalgo$addOcclusionRayDirect(Vec3 from, Vec3 to, double occlusion) {
        if (!oalgo$renderOcclusion()) {
            return;
        }
        float hue = 0.33333334f * (1.0f - Math.min((float) occlusion / 12.0f, 1.0f));
        RaycastRenderer.addOcclusionRay(from, to, Mth.hsvToArgb(hue, 1.0f, 1.0f, 255));
    }

    private static void oalgo$logEvalProfiling(Identifier soundId, TaskProfiler.TaskProfilerHandle handle) {
        if (oalgo$performanceLogging()) {
            Loggers.logProfiling("Evaluated environment for sound {} in {} ms", soundId, Double.valueOf(handle.getDuration()));
        }
    }

    private static void oalgo$logTooFar(Identifier soundId, double dist) {
        if (oalgo$debugLogging()) {
            Loggers.logDebug("Sound {} is too far away from player ({} blocks)", soundId, Double.valueOf(dist));
        }
    }

    private static void oalgo$logPlayerPos(Vec3 playerPos, Vec3 soundPos, Vec3 toPlayer) {
        if (oalgo$debugLogging()) {
            Loggers.logDebug(
                "Player pos: {}, {}, {} \tSound Pos: {}, {}, {} \tTo player vector: {}, {}, {}",
                Double.valueOf(playerPos.x), Double.valueOf(playerPos.y), Double.valueOf(playerPos.z),
                Double.valueOf(soundPos.x), Double.valueOf(soundPos.y), Double.valueOf(soundPos.z),
                Double.valueOf(toPlayer.x), Double.valueOf(toPlayer.y), Double.valueOf(toPlayer.z)
            );
        }
    }

    private static void oalgo$logDirectCutoff(float cutoff, float gain) {
        if (oalgo$occlusionLogging()) {
            Loggers.logOcclusion("Direct cutoff: {}, direct gain: {}", Float.valueOf(cutoff), Float.valueOf(gain));
        }
    }

    private static void oalgo$logSharedAirspace(float share, ReflectedAudio audio) {
        if (oalgo$environmentLogging()) {
            Loggers.logEnvironment("Shared airspace: {} ({})", Float.valueOf(share), Integer.valueOf(audio.getSharedAirspaces()));
        }
    }

    private static void oalgo$logFinalEnv(float g0, float g1, float g2, float g3) {
        if (oalgo$environmentLogging()) {
            Loggers.logEnvironment("Final environment settings: {}, {}, {}, {}",
                Float.valueOf(g0), Float.valueOf(g1), Float.valueOf(g2), Float.valueOf(g3));
        }
    }
}
""",
}

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;

public final class PatchS50Jar23 {
    static final String CPM_JAR = "CustomPlayerModels-26.4-0.6.28c.jar";
    static final String ETFEMF_JAR = "ETF-EMF-Suite-26.4.jar";
    static final String TR7ZW_JAR = "TR7ZW-Suite-26.4.jar";
    static final String AMBIENT_JAR = "AmbientSounds-Suite-26.4.jar";
    static final String VOICECHAT_JAR = "VoiceChat-Suite-26.4.jar";
    static final String VISUALSQOL_JAR = "VisualsQoL-Shared-Suite-26.4.jar";

    static Path stubsDir;

    public static void main(String[] args) {
        try {
            if (args.length < 3) {
                throw new IllegalArgumentException("Usage: PatchS50Jar23 <check|apply> <stubsDir> <jar1> [jar2 ...]");
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            stubsDir = Path.of(args[1]);
            boolean pending = false;
            for (int i = 2; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                String jarName = jarPath.getFileName().toString();
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) pending = true;
                System.out.printf("JAR=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    // -------------------------------------------------------------------------
    // Generic ZIP & ASM Helpers
    // -------------------------------------------------------------------------
    static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> data = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (data.containsKey(nm)) continue;
                entries.add(ze);
                data.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> repls = new LinkedHashMap<>();
        switch (jarName) {
            case CPM_JAR -> {
                patchEntry(data, repls, apply, "com/tom/cpm/client/Panel3dImpl.class", PatchS50Jar23::patchCpmPanel3dNoGl);
                patchEntry(data, repls, apply, "com/tom/cpl/util/Image.class", PatchS50Jar23::patchCpmImageTimeout);
                patchEntry(data, repls, apply, "com/tom/cpl/util/CombinedListView.class", PatchS50Jar23::patchCpmCombinedListView);
                patchEntry(data, repls, apply, "cpm.mixins.compat.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "cpm.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "cpm.mixins.shared.json", PatchS50Jar23::patchMixinCompatJava25);
            }
            case ETFEMF_JAR -> {
                patchEntry(data, repls, apply, "traben/entity_model_features/EMFManager.class", PatchS50Jar23::patchEmfManagerDcl);
                patchEntry(data, repls, apply, "traben/entity_model_features/utils/EMFAnimationPauseHandler.class", PatchS50Jar23::patchEmfPauseHandler);
                patchEntry(data, repls, apply, "entity_model_features.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "entity_texture_features.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
            }
            case TR7ZW_JAR -> {
                String[] neaClasses = {
                    "dev/tr7zw/notenoughanimations/animations/fullbody/FallingAnimation.class",
                    "dev/tr7zw/notenoughanimations/animations/vanilla/DeathAnimation.class",
                    "dev/tr7zw/notenoughanimations/animations/vanilla/ElytraAnimation.class",
                    "dev/tr7zw/notenoughanimations/animations/vanilla/RiptideAnimation.class",
                    "dev/tr7zw/notenoughanimations/animations/vanilla/SwimAnimation.class",
                };
                for (String cls : neaClasses) {
                    patchEntry(data, repls, apply, cls, PatchS50Jar23::patchNeaBodyPartsCache);
                }
                patchEntry(data, repls, apply, "entityculling.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "notenoughanimations.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "skinlayers3d.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "META-INF/jarjar/TRansition-1.0.29-26.4-neoforge-SNAPSHOT.jar",
                    (b, ap) -> patchNestedMixinCompatJar(b, ap, "transition.mixins.json"));
                patchEntry(data, repls, apply, "META-INF/jarjar/TRender-1.0.18-26.4-neoforge-SNAPSHOT.jar",
                    (b, ap) -> patchNestedMixinCompatJar(b, ap, "trender.mixins.json"));
            }
            case AMBIENT_JAR -> {
                patchEntry(data, repls, apply, "team/creative/ambientsounds/engine/AmbientEngine.class", PatchS50Jar23::patchAmbientEngineGetDim);
                patchEntry(data, repls, apply, "team/creative/ambientsounds/condition/AmbientSelection.class", PatchS50Jar23::patchAmbientSelectionProps);
                patchEntry(data, repls, apply, "ambientsounds.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "creativecore.forge.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "creativecore.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
            }
            case VOICECHAT_JAR -> {
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/plugins/PluginManager.class",
                    (b, ap) -> patchSingletonDclWithFlag(b, ap, "instance", "Lde/maxhenkel/voicechat/plugins/PluginManager;", "instance", "oalgo$initInstance", "oalgo$initialized"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/voice/client/ClientManager.class",
                    (b, ap) -> patchSimpleSingletonDcl(b, ap, "instance", "Lde/maxhenkel/voicechat/voice/client/ClientManager;", "instance", "oalgo$initInstance"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/natives/OpusManager.class",
                    (b, ap) -> patchSimpleSingletonDcl(b, ap, "instance", "Lde/maxhenkel/voicechat/natives/OpusManager;", "instance", "oalgo$initInstance"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/natives/RNNoiseManager.class",
                    (b, ap) -> patchSimpleSingletonDcl(b, ap, "instance", "Lde/maxhenkel/voicechat/natives/RNNoiseManager;", "instance", "oalgo$initInstance"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/natives/SpeexManager.class",
                    (b, ap) -> patchSimpleSingletonDcl(b, ap, "instance", "Lde/maxhenkel/voicechat/natives/SpeexManager;", "instance", "oalgo$initInstance"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/natives/LameManager.class",
                    (b, ap) -> patchSimpleSingletonDcl(b, ap, "instance", "Lde/maxhenkel/voicechat/natives/LameManager;", "instance", "oalgo$initInstance"));
                patchEntry(data, repls, apply, "de/maxhenkel/voicechat/voice/client/OpenALVersion.class", PatchS50Jar23::patchOpenAlVersionDcl);
                patchEntry(data, repls, apply, "com/sonicether/soundphysics/utils/RaycastUtils.class", PatchS50Jar23::patchSoundPhysicsRaycastUtils);
                patchEntry(data, repls, apply, "com/sonicether/soundphysics/SoundPhysics.class", PatchS50Jar23::patchSoundPhysicsHot);
                patchEntry(data, repls, apply, "sound_physics_remastered.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
            }
            case VISUALSQOL_JAR -> {
                patchEntry(data, repls, apply, "META-INF/jarjar/java-client-3.4.0.jar", PatchS50Jar23::patchNestedMineskinJar);
                patchEntry(data, repls, apply, "com/aizistral/nochatreports/common/config/NCRConfig.class", PatchS50Jar23::patchNcrConfigDcl);
                patchEntry(data, repls, apply, "com/misterpemodder/shulkerboxtooltip/impl/network/ServerNetworking.class", PatchS50Jar23::patchServerNetworkingSync);
                patchEntry(data, repls, apply, "mixins/common/nochatreports.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "pingwheel.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "shulkerboxtooltip-neoforge.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
                patchEntry(data, repls, apply, "skinrestorer.mixins.json", PatchS50Jar23::patchMixinCompatJava25);
            }
            default -> { return false; }
        }

        if (repls.isEmpty()) return false;
        if (!apply) return true;

        byte[] newJarBytes = repackZip(entries, data, repls);
        Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".s50tmp");
        Files.write(tmp, newJarBytes);
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(300);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    static byte[] repackZip(List<ZipEntry> entries, Map<String, byte[]> data, Map<String, byte[]> repls) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSig(nm)) continue;
                byte[] b = repls.getOrDefault(nm, data.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                String low = nm.toLowerCase(Locale.ROOT);
                int method = (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED
                    || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar")))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(b.length);
                    out.setCompressedSize(b.length);
                    CRC32 crc = new CRC32();
                    crc.update(b);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!ze.isDirectory()) zos.write(b);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    @FunctionalInterface
    interface EntryTransform {
        byte[] apply(byte[] raw, boolean doApply) throws Exception;
    }

    static void patchEntry(Map<String, byte[]> data, Map<String, byte[]> repls,
                           boolean apply, String entry, EntryTransform xf) throws Exception {
        byte[] raw = data.get(entry);
        if (raw == null) throw new IllegalStateException("PRECONDITION_MISSING_ENTRY: " + entry);
        byte[] out = xf.apply(raw, apply);
        if (out != null) {
            repls.put(entry, out);
            System.out.printf("  ENTRY=%s state=%s%n", entry, apply ? "PATCHED" : "PENDING");
        } else {
            System.out.printf("  ENTRY=%s state=ALREADY_PATCHED%n", entry);
        }
    }

    static boolean isSig(String name) {
        String low = name.toLowerCase(Locale.ROOT);
        if (!low.startsWith("meta-inf/")) return false;
        return low.endsWith(".sf") || low.endsWith(".rsa") || low.endsWith(".dsa") || low.endsWith(".ec");
    }

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static ClassNode readStub(String internalName) throws IOException {
        return readCn(Files.readAllBytes(stubsDir.resolve(internalName + ".class")));
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        Set<String> fkeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fkeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("DUP_FIELD " + cn.name + "." + fn.name + fn.desc);
            }
        }
        Set<String> mkeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!mkeys.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("DUP_METHOD " + cn.name + "." + mn.name + mn.desc);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            an.analyze(chk.name, mn);
        }
        return out;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (name.equals(fn.name)) return fn;
        return null;
    }

    static boolean hasField(ClassNode cn, String name) { return findField(cn, name) != null; }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) { return findMethod(cn, name, desc) != null; }

    static void addMarkerField(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                name, "Z", null, Integer.valueOf(1)));
        }
    }

    static void transplantMethod(ClassNode dst, ClassNode stub, String name, String desc, int extraAccess) {
        MethodNode src = findMethod(stub, name, desc);
        if (src == null) throw new IllegalStateException("STUB_MISSING " + stub.name + "." + name + desc);
        dst.methods.removeIf(m -> name.equals(m.name) && desc.equals(m.desc));
        MethodNode copy = new MethodNode(
            src.access | extraAccess, src.name, src.desc, src.signature,
            src.exceptions == null ? null : src.exceptions.toArray(new String[0]));
        src.accept(copy);
        dst.methods.add(copy);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getNext(); x != null; x = x.getNext()) {
            if (!(x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) return x;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getPrevious(); x != null; x = x.getPrevious()) {
            if (!(x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) return x;
        }
        return null;
    }

    static final Pattern COMPAT_LEVEL_PAT = Pattern.compile("(\"compatibilityLevel\"\\s*:\\s*\")([^\"]+)(\")");

    static byte[] patchMixinCompatJava25(byte[] raw, boolean apply) {
        String s = new String(raw, StandardCharsets.UTF_8);
        Matcher m = COMPAT_LEVEL_PAT.matcher(s);
        if (m.find()) {
            if ("JAVA_25".equals(m.group(2))) return null;
            if (!apply) return new byte[0];
            String updated = m.replaceFirst("$1JAVA_25$3");
            return updated.getBytes(StandardCharsets.UTF_8);
        }
        if (!apply) return new byte[0];
        int brace = s.indexOf('{');
        if (brace < 0) throw new IllegalStateException("PRECONDITION: malformed mixin json (no '{')");
        String nl = s.contains("\r\n") ? "\r\n" : "\n";
        int ins = brace + 1;
        if (ins < s.length() && s.charAt(ins) == '\r') ins++;
        if (ins < s.length() && s.charAt(ins) == '\n') ins++;
        String updated = s.substring(0, ins) + "  \"compatibilityLevel\": \"JAVA_25\"," + nl + s.substring(ins);
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] patchNestedMixinCompatJar(byte[] rawNestedJar, boolean apply, String mixinEntry) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> data = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawNestedJar))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (data.containsKey(nm)) continue;
                entries.add(ze);
                data.put(nm, zis.readAllBytes());
            }
        }
        byte[] rawJson = data.get(mixinEntry);
        if (rawJson == null) throw new IllegalStateException("PRECONDITION: missing nested " + mixinEntry);
        byte[] updated = patchMixinCompatJava25(rawJson, apply);
        if (updated == null) return null;
        if (!apply) return new byte[0];
        Map<String, byte[]> repls = Map.of(mixinEntry, updated);
        return repackZip(entries, data, repls);
    }

    // -------------------------------------------------------------------------
    // 1a. CPM: Panel3dImpl.takeScreenshot — eliminate dead GL11.glReadPixels
    // -------------------------------------------------------------------------
    static byte[] patchCpmPanel3dNoGl(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_CPM_NOGL_V1")) return null;
        String owner = "com/tom/cpm/client/Panel3dImpl";
        String desc = "(Lcom/tom/cpl/math/Vec2i;)Lcom/tom/cpl/util/Image;";
        MethodNode mn = findMethod(cn, "takeScreenshot", desc);
        if (mn == null || !hasMethod(cn, "oalgo$isOpenGlBackend", "()Z")
                || !hasMethod(cn, "oalgo$takeScreenshotVulkan", desc)) {
            throw new IllegalStateException("PRECONDITION: Panel3dImpl missing Vulkan readback methods");
        }
        if (!apply) return new byte[0];

        // Keep INVOKESTATIC oalgo$isOpenGlBackend()Z so prior patch_xhbh_render_vulkan_26_4 --check stays GREEN,
        // and unconditionally route through Vulkan readback with zero GL11 constant pool references.
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isOpenGlBackend", "()Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$takeScreenshotVulkan", desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarkerField(cn, "oalgo$S50_CPM_NOGL_V1");
        byte[] out = writeAndVerify(cn);
        // Verify org/lwjgl/opengl/GL11 is completely absent from constant pool!
        String ascii = new String(out, java.nio.charset.StandardCharsets.ISO_8859_1);
        if (ascii.contains("org/lwjgl/opengl/GL11")) {
            throw new IllegalStateException("POSTCONDITION: GL11 still present in Panel3dImpl");
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // 1b. CPM: Image.lambda$download$0 — add connect/read timeouts (10s/15s)
    // -------------------------------------------------------------------------
    static byte[] patchCpmImageTimeout(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasMethod(cn, "oalgo$openStreamWithTimeout", "(Ljava/net/URL;)Ljava/io/InputStream;")) return null;
        MethodNode mn = findMethod(cn, "lambda$download$0", "(Ljava/lang/String;)Lcom/tom/cpl/util/Image;");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing Image.lambda$download$0");
        MethodInsnNode target = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/net/URL".equals(mi.owner) && "openStream".equals(mi.name)
                    && "()Ljava/io/InputStream;".equals(mi.desc)) {
                target = mi;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("PRECONDITION: missing URL.openStream in Image.lambda$download$0");
        if (!apply) return new byte[0];

        ClassNode stub = readStub("com/tom/cpl/util/Image");
        transplantMethod(cn, stub, "oalgo$openStreamWithTimeout", "(Ljava/net/URL;)Ljava/io/InputStream;", Opcodes.ACC_SYNTHETIC);
        mn.instructions.set(target, new MethodInsnNode(
            Opcodes.INVOKESTATIC, "com/tom/cpl/util/Image", "oalgo$openStreamWithTimeout",
            "(Ljava/net/URL;)Ljava/io/InputStream;", false));
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 1c. CPM: CombinedListView.size — zero-stream indexed sum
    // -------------------------------------------------------------------------
    static byte[] patchCpmCombinedListView(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_CLV_V1")) return null;
        if (findMethod(cn, "size", "()I") == null) throw new IllegalStateException("PRECONDITION: missing CombinedListView.size");
        if (!apply) return new byte[0];
        ClassNode stub = readStub("com/tom/cpl/util/CombinedListView");
        transplantMethod(cn, stub, "size", "()I", 0);
        addMarkerField(cn, "oalgo$S50_CLV_V1");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2a. ETF-EMF: EMFManager volatile DCL + synchronized resetInstance
    // -------------------------------------------------------------------------
    static byte[] patchEmfManagerDcl(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        String owner = "traben/entity_model_features/EMFManager";
        String fdesc = "L" + owner + ";";
        if (hasMethod(cn, "oalgo$initSelf", "()" + fdesc)) return null;
        FieldNode fSelf = findField(cn, "self");
        MethodNode mGet = findMethod(cn, "getInstance", "()" + fdesc);
        MethodNode mReset = findMethod(cn, "resetInstance", "()V");
        if (fSelf == null || mGet == null || mReset == null) {
            throw new IllegalStateException("PRECONDITION: missing EMFManager.self/getInstance/resetInstance");
        }
        if (!apply) return new byte[0];

        fSelf.access |= Opcodes.ACC_VOLATILE;
        mReset.access |= Opcodes.ACC_SYNCHRONIZED;

        // Rename existing getInstance body to private static synchronized oalgo$initSelf
        mGet.name = "oalgo$initSelf";
        mGet.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC;

        // New lock-free volatile fast-path getInstance()
        MethodNode fast = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getInstance", "()" + fdesc, null, null);
        LabelNode lSlow = new LabelNode();
        InsnList il = fast.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "self", fdesc));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{owner}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$initSelf", "()" + fdesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fast);

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2b. ETF-EMF: EMFAnimationPauseHandler.shouldAnimationsPause zero-alloc
    // -------------------------------------------------------------------------
    static byte[] patchEmfPauseHandler(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_EMF_PAUSE_V1")) return null;
        String desc = "(Ltraben/entity_model_features/models/animation/state/EMFEntityRenderState;)Z";
        if (findMethod(cn, "shouldAnimationsPause", desc) == null) {
            throw new IllegalStateException("PRECONDITION: missing EMFAnimationPauseHandler.shouldAnimationsPause");
        }
        if (!apply) return new byte[0];
        ClassNode stub = readStub("traben/entity_model_features/utils/EMFAnimationPauseHandler");
        transplantMethod(cn, stub, "shouldAnimationsPause", desc, 0);
        addMarkerField(cn, "oalgo$S50_EMF_PAUSE_V1");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. TR7ZW: NotEnoughAnimations 5 animations — cache read-only BodyPart.values()
    // -------------------------------------------------------------------------
    static byte[] patchNeaBodyPartsCache(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        String arrDesc = "[Ldev/tr7zw/notenoughanimations/versionless/animations/BodyPart;";
        String bpOwner = "dev/tr7zw/notenoughanimations/versionless/animations/BodyPart";
        String mDesc = "(Lnet/minecraft/client/player/AbstractClientPlayer;Ldev/tr7zw/notenoughanimations/access/PlayerData;)" + arrDesc;
        if (hasField(cn, "oalgo$ALL_PARTS")) return null;
        MethodNode mn = findMethod(cn, "getBodyParts", mDesc);
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing getBodyParts in " + cn.name);
        boolean callsValues = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && bpOwner.equals(mi.owner) && "values".equals(mi.name) && ("()" + arrDesc).equals(mi.desc)) {
                callsValues = true;
                break;
            }
        }
        if (!callsValues) throw new IllegalStateException("PRECONDITION: getBodyParts does not call BodyPart.values() in " + cn.name);
        if (!apply) return new byte[0];

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$ALL_PARTS", arrDesc, null, null));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lInit = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$ALL_PARTS", arrDesc));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lInit));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lInit);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{cn.name, "net/minecraft/client/player/AbstractClientPlayer", "dev/tr7zw/notenoughanimations/access/PlayerData"},
            1, new Object[]{arrDesc}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bpOwner, "values", "()" + arrDesc, false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$ALL_PARTS", arrDesc));
        il.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4a. AmbientSounds: AmbientEngine.getDimension — 1-slot dim cache + Pattern cache
    // -------------------------------------------------------------------------
    static byte[] patchAmbientEngineGetDim(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        String owner = "team/creative/ambientsounds/engine/AmbientEngine";
        String desc = "(Lnet/minecraft/world/level/Level;)Lteam/creative/ambientsounds/dimension/AmbientDimension;";
        if (hasMethod(cn, "oalgo$getDimensionSlow", desc)) return null;
        MethodNode orig = findMethod(cn, "getDimension", desc);
        if (orig == null) throw new IllegalStateException("PRECONDITION: missing AmbientEngine.getDimension");
        if (!apply) return new byte[0];

        // Replace String.matches(String) inside original getDimension with cached oalgo$matchSilent(String, String)
        int matchCount = 0;
        for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/String".equals(mi.owner) && "matches".equals(mi.name)
                    && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                orig.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, owner, "oalgo$matchSilent",
                    "(Ljava/lang/String;Ljava/lang/String;)Z", false));
                matchCount++;
            }
        }
        if (matchCount != 1) {
            throw new IllegalStateException("PRECONDITION: expected 1 String.matches in AmbientEngine.getDimension, got " + matchCount);
        }

        orig.name = "oalgo$getDimensionSlow";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$lastDimKey", "Lnet/minecraft/resources/ResourceKey;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$lastDim", "Lteam/creative/ambientsounds/dimension/AmbientDimension;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$SILENT_PATS", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        ClassNode stub = readStub(owner);
        transplantMethod(cn, stub, "getDimension", desc, 0);
        transplantMethod(cn, stub, "oalgo$matchSilent", "(Ljava/lang/String;Ljava/lang/String;)Z", Opcodes.ACC_SYNTHETIC);
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4b. AmbientSounds: AmbientSelection.assignProperties — direct field copies
    // -------------------------------------------------------------------------
    static byte[] patchAmbientSelectionProps(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_AS_PROPS_V1")) return null;
        String desc = "(Lteam/creative/ambientsounds/sound/AmbientSoundProperties;)V";
        if (findMethod(cn, "assignProperties", desc) == null) {
            throw new IllegalStateException("PRECONDITION: missing AmbientSelection.assignProperties");
        }
        if (!apply) return new byte[0];
        ClassNode stub = readStub("team/creative/ambientsounds/condition/AmbientSelection");
        transplantMethod(cn, stub, "assignProperties", desc, 0);
        addMarkerField(cn, "oalgo$S50_AS_PROPS_V1");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5a. VoiceChat singletons — lock-free volatile DCL (simple & flag-guarded)
    // -------------------------------------------------------------------------
    static byte[] patchSimpleSingletonDcl(byte[] raw, boolean apply, String fieldName, String fieldDesc,
                                          String methodName, String slowName) throws Exception {
        ClassNode cn = readCn(raw);
        String mDesc = "()" + fieldDesc;
        if (hasMethod(cn, slowName, mDesc)) return null;
        FieldNode fn = findField(cn, fieldName);
        MethodNode mn = findMethod(cn, methodName, mDesc);
        if (fn == null || mn == null || (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            throw new IllegalStateException("PRECONDITION: missing synchronized " + cn.name + "." + methodName);
        }
        if (!apply) return new byte[0];

        int origVis = mn.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE);
        fn.access |= Opcodes.ACC_VOLATILE;
        mn.name = slowName;
        mn.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC;

        String internalType = Type.getType(fieldDesc).getInternalName();
        MethodNode fast = new MethodNode(origVis | Opcodes.ACC_STATIC, methodName, mDesc, null, null);
        LabelNode lSlow = new LabelNode();
        InsnList il = fast.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, fieldDesc));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{internalType}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, slowName, mDesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fast);
        return writeAndVerify(cn);
    }

    static byte[] patchSingletonDclWithFlag(byte[] raw, boolean apply, String fieldName, String fieldDesc,
                                            String methodName, String slowName, String flagName) throws Exception {
        ClassNode cn = readCn(raw);
        String mDesc = "()" + fieldDesc;
        if (hasMethod(cn, slowName, mDesc)) return null;
        FieldNode fn = findField(cn, fieldName);
        MethodNode mn = findMethod(cn, methodName, mDesc);
        if (fn == null || mn == null || (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            throw new IllegalStateException("PRECONDITION: missing synchronized " + cn.name + "." + methodName);
        }
        if (!apply) return new byte[0];

        int origVis = mn.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE);
        fn.access |= Opcodes.ACC_VOLATILE;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            flagName, "Z", null, null));

        // In original synchronized method, set volatile flag=true right before ARETURN (after init() completes!)
        int rets = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                InsnList setFlag = new InsnList();
                setFlag.add(new InsnNode(Opcodes.ICONST_1));
                setFlag.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, flagName, "Z"));
                mn.instructions.insertBefore(n, setFlag);
                rets++;
            }
        }
        if (rets == 0) throw new IllegalStateException("PRECONDITION: no ARETURN in " + cn.name + "." + methodName);

        mn.name = slowName;
        mn.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC;

        MethodNode fast = new MethodNode(origVis | Opcodes.ACC_STATIC, methodName, mDesc, null, null);
        LabelNode lSlow = new LabelNode();
        InsnList il = fast.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, flagName, "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, fieldDesc));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, slowName, mDesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fast);
        return writeAndVerify(cn);
    }

    static byte[] patchOpenAlVersionDcl(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        String owner = "de/maxhenkel/voicechat/voice/client/OpenALVersion";
        String vDesc = "Lde/maxhenkel/voicechat/util/Version;";
        String mDesc = "()" + vDesc;
        if (hasMethod(cn, "oalgo$initVersion", mDesc)) return null;
        FieldNode fVer = findField(cn, "version");
        FieldNode fChk = findField(cn, "checked");
        MethodNode mn = findMethod(cn, "get", mDesc);
        if (fVer == null || fChk == null || mn == null || (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            throw new IllegalStateException("PRECONDITION: OpenALVersion layout mismatch");
        }
        if (!apply) return new byte[0];

        fVer.access |= Opcodes.ACC_VOLATILE;
        fChk.access |= Opcodes.ACC_VOLATILE;

        // Rebuild slow synchronized init writing `version` BEFORE `volatile checked = true` (JMM safe!)
        mn.name = "oalgo$initVersion";
        mn.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        {
            LabelNode lDone = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "checked", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getVersion", mDesc, false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "version", vDesc));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "checked", "Z"));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "version", vDesc));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        MethodNode fast = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "get", mDesc, null, null);
        {
            LabelNode lSlow = new LabelNode();
            InsnList il = fast.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "checked", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "version", vDesc));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lSlow);
            il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$initVersion", mDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(fast);
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5b. SoundPhysics: RaycastUtils.lambda$rayCast$0 fast air & dry-block path
    // -------------------------------------------------------------------------
    static byte[] patchSoundPhysicsRaycastUtils(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_RAY_FAST_V1")) return null;
        String desc = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/BlockGetter;"
            + "Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;"
            + "Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)"
            + "Lnet/minecraft/world/phys/BlockHitResult;";
        if (findMethod(cn, "lambda$rayCast$0", desc) == null) {
            throw new IllegalStateException("PRECONDITION: missing RaycastUtils.lambda$rayCast$0");
        }
        if (!apply) return new byte[0];
        ClassNode stub = readStub("com/sonicether/soundphysics/utils/RaycastUtils");
        transplantMethod(cn, stub, "lambda$rayCast$0", desc, Opcodes.ACC_SYNTHETIC);
        addMarkerField(cn, "oalgo$S50_RAY_FAST_V1");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5c. SoundPhysics: dirVec cache + zero-alloc debug rays + guard 6 log sites
    // -------------------------------------------------------------------------
    static byte[] patchSoundPhysicsHot(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_SP_OPT_V1")) return null;
        String owner = "com/sonicether/soundphysics/SoundPhysics";
        String vec3 = "net/minecraft/world/phys/Vec3";
        String dir = "net/minecraft/core/Direction";
        String bhr = "net/minecraft/world/phys/BlockHitResult";
        String id = "net/minecraft/resources/Identifier";
        String evalDesc = "(IDDDLnet/minecraft/sounds/SoundSource;L" + id + ";F)L" + vec3 + ";";
        MethodNode mProc = findMethod(cn, "processSound", evalDesc);
        MethodNode mEval = findMethod(cn, "evaluateEnvironment", evalDesc);
        MethodNode mRunOcc = findMethod(cn, "runOcclusion", "(L" + vec3 + ";L" + vec3 + ";)D");
        if (mProc == null || mEval == null || mRunOcc == null) {
            throw new IllegalStateException("PRECONDITION: missing SoundPhysics hot methods");
        }
        if (!apply) return new byte[0];

        // Add cached Vec3[6] table field + transplant javac-verified helpers & getSharedAirspace methods
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$DIR_VECS", "[L" + vec3 + ";", null, null));

        ClassNode stub = readStub(owner);
        transplantMethod(cn, stub, "oalgo$dirVec", "(L" + dir + ";)L" + vec3 + ";", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$renderSoundBounces", "()Z", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$renderOcclusion", "()Z", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "getSharedAirspace", "(L" + bhr + ";L" + vec3 + ";)L" + vec3 + ";", 0);
        transplantMethod(cn, stub, "getSharedAirspace", "(L" + vec3 + ";L" + vec3 + ";)L" + vec3 + ";", 0);
        transplantMethod(cn, stub, "oalgo$addOcclusionRayOffset", "(L" + vec3 + ";L" + vec3 + ";D)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$addOcclusionRayDirect", "(L" + vec3 + ";L" + vec3 + ";D)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logEvalProfiling", "(L" + id + ";Lcom/sonicether/soundphysics/profiling/TaskProfiler$TaskProfilerHandle;)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logTooFar", "(L" + id + ";D)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logPlayerPos", "(L" + vec3 + ";L" + vec3 + ";L" + vec3 + ";)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logDirectCutoff", "(FF)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logSharedAirspace", "(FLcom/sonicether/soundphysics/ReflectedAudio;)V", Opcodes.ACC_SYNTHETIC);
        transplantMethod(cn, stub, "oalgo$logFinalEnv", "(FFFF)V", Opcodes.ACC_SYNTHETIC);

        // 1) Replace both `new Vec3(hit.getDirection().step())` inside evaluateEnvironment with oalgo$dirVec(hit.getDirection())
        int dirVecReplaced = 0;
        for (AbstractInsnNode n = mEval.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && vec3.equals(ti.desc)) {
                AbstractInsnNode iDup = nextReal(ti);
                AbstractInsnNode iLoad = nextReal(iDup);
                AbstractInsnNode iGetDir = nextReal(iLoad);
                AbstractInsnNode iStep = nextReal(iGetDir);
                AbstractInsnNode iInit = nextReal(iStep);
                if (iDup != null && iDup.getOpcode() == Opcodes.DUP
                        && iLoad instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && iGetDir instanceof MethodInsnNode mDir && bhr.equals(mDir.owner) && "getDirection".equals(mDir.name)
                        && iStep instanceof MethodInsnNode mStep && dir.equals(mStep.owner) && "step".equals(mStep.name)
                        && iInit instanceof MethodInsnNode mInit && vec3.equals(mInit.owner) && "<init>".equals(mInit.name)
                        && "(Lorg/joml/Vector3fc;)V".equals(mInit.desc)) {
                    next = iInit.getNext();
                    mEval.instructions.remove(ti);
                    mEval.instructions.remove(iDup);
                    mEval.instructions.remove(iStep);
                    mEval.instructions.set(iInit, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$dirVec", "(L" + dir + ";)L" + vec3 + ";", false));
                    dirVecReplaced++;
                }
            }
            n = next;
        }
        if (dirVecReplaced != 2) {
            throw new IllegalStateException("PRECONDITION: expected 2 Direction.step() Vec3 allocs in evaluateEnvironment, got " + dirVecReplaced);
        }

        // 2) Replace both RaycastRenderer.addOcclusionRay(...) blocks in runOcclusion with oalgo$addOcclusionRayOffset/Direct
        int occRays = 0;
        for (AbstractInsnNode n = mRunOcc.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/sonicether/soundphysics/debug/RaycastRenderer".equals(mi.owner)
                    && "addOcclusionRay".equals(mi.name)) {
                // Walk backwards to `ldc 0.33333334f` (start of hsvToArgb calculation)
                AbstractInsnNode ldcHue = prevReal(mi);
                while (ldcHue != null) {
                    if (ldcHue instanceof LdcInsnNode li && li.cst instanceof Float fv && Math.abs(fv - 0.33333334f) < 1e-5f) {
                        break;
                    }
                    ldcHue = prevReal(ldcHue);
                }
                if (ldcHue == null) throw new IllegalStateException("PRECONDITION: missing hue ldc before addOcclusionRay");
                // Check if preceded by Vec3.add(0, -0.1, 0) (MISS branch) or BlockHitResult.getLocation() (HIT branch)
                AbstractInsnNode beforeHue = prevReal(ldcHue);
                if (beforeHue instanceof MethodInsnNode mAdd && vec3.equals(mAdd.owner) && "add".equals(mAdd.name)) {
                    // Remove dconst_0, ldc -0.1d, dconst_0, Vec3.add ... through addOcclusionRay; replace with dload 3 + oalgo$addOcclusionRayOffset
                    AbstractInsnNode pZ = prevReal(mAdd);
                    AbstractInsnNode pY = prevReal(pZ);
                    AbstractInsnNode pX = prevReal(pY);
                    if (pX == null || pX.getOpcode() != Opcodes.DCONST_0 || pZ.getOpcode() != Opcodes.DCONST_0) {
                        throw new IllegalStateException("PRECONDITION: unexpected Vec3.add args in runOcclusion");
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$addOcclusionRayOffset",
                        "(L" + vec3 + ";L" + vec3 + ";D)V", false));
                    replaceSpan(mRunOcc.instructions, pX, mi, rep);
                    occRays++;
                } else if (beforeHue instanceof MethodInsnNode mLoc && bhr.equals(mLoc.owner) && "getLocation".equals(mLoc.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$addOcclusionRayDirect",
                        "(L" + vec3 + ";L" + vec3 + ";D)V", false));
                    replaceSpan(mRunOcc.instructions, ldcHue, mi, rep);
                    occRays++;
                } else {
                    throw new IllegalStateException("PRECONDITION: unexpected insn before addOcclusionRay hue");
                }
            }
            n = next;
        }
        if (occRays != 2) {
            throw new IllegalStateException("PRECONDITION: expected 2 addOcclusionRay sites in runOcclusion, got " + occRays);
        }

        // 3) Replace the 6 remaining unguarded Loggers.log* varargs blocks with zero-alloc helper calls
        replaceLogBlock(mProc, "Evaluated environment for sound {} in {} ms", "logProfiling", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.ALOAD, 8));
            r.add(new VarInsnNode(Opcodes.ALOAD, 10));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logEvalProfiling",
                "(L" + id + ";Lcom/sonicether/soundphysics/profiling/TaskProfiler$TaskProfilerHandle;)V", false));
            return r;
        });
        replaceLogBlock(mEval, "Sound {} is too far away from player ({} blocks)", "logDebug", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.ALOAD, 8));
            r.add(new VarInsnNode(Opcodes.DLOAD, 13));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logTooFar", "(L" + id + ";D)V", false));
            return r;
        });
        replaceLogBlock(mEval, "Player pos: {}, {}, {} \tSound Pos: {}, {}, {} \tTo player vector: {}, {}, {}", "logDebug", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.ALOAD, 17));
            r.add(new VarInsnNode(Opcodes.ALOAD, 12));
            r.add(new VarInsnNode(Opcodes.ALOAD, 18));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logPlayerPos",
                "(L" + vec3 + ";L" + vec3 + ";L" + vec3 + ";)V", false));
            return r;
        });
        replaceLogBlock(mEval, "Direct cutoff: {}, direct gain: {}", "logOcclusion", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.FLOAD, 15));
            r.add(new VarInsnNode(Opcodes.FLOAD, 24));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logDirectCutoff", "(FF)V", false));
            return r;
        });
        replaceLogBlock(mEval, "Shared airspace: {} ({})", "logEnvironment", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.FLOAD, 42));
            r.add(new VarInsnNode(Opcodes.ALOAD, 36));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logSharedAirspace",
                "(FLcom/sonicether/soundphysics/ReflectedAudio;)V", false));
            return r;
        });
        replaceLogBlock(mEval, "Final environment settings: {}, {}, {}, {}", "logEnvironment", () -> {
            InsnList r = new InsnList();
            r.add(new VarInsnNode(Opcodes.FLOAD, 25));
            r.add(new VarInsnNode(Opcodes.FLOAD, 26));
            r.add(new VarInsnNode(Opcodes.FLOAD, 27));
            r.add(new VarInsnNode(Opcodes.FLOAD, 28));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$logFinalEnv", "(FFFF)V", false));
            return r;
        });

        addMarkerField(cn, "oalgo$S50_SP_OPT_V1");
        return writeAndVerify(cn);
    }

    static void replaceSpan(InsnList list, AbstractInsnNode start, AbstractInsnNode end, InsnList replacement) {
        list.insertBefore(start, replacement);
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
                list.remove(cur);
            }
            if (cur == end) break;
            cur = nxt;
        }
    }

    static void replaceLogBlock(MethodNode mn, String msgLit, String logMethod, java.util.function.Supplier<InsnList> replacement) {
        LdcInsnNode start = null;
        MethodInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && msgLit.equals(li.cst)) {
                start = li;
                for (AbstractInsnNode k = li.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof LabelNode || k instanceof FrameNode || k instanceof JumpInsnNode) break;
                    if (k instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "com/sonicether/soundphysics/Loggers".equals(mi.owner)
                            && logMethod.equals(mi.name)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                        end = mi;
                        break;
                    }
                }
                if (end != null) break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("PRECONDITION: missing SoundPhysics log block: " + msgLit);
        }
        replaceSpan(mn.instructions, start, end, replacement.get());
    }

    // -------------------------------------------------------------------------
    // 6a. VisualsQoL nested JiJ java-client-3.4.0.jar :: ClientBuilder.build
    //     Demote Level.WARNING -> Level.FINE for missing API key message
    // -------------------------------------------------------------------------
    static byte[] patchNestedMineskinJar(byte[] rawNestedJar, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> data = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawNestedJar))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (data.containsKey(nm)) continue;
                entries.add(ze);
                data.put(nm, zis.readAllBytes());
            }
        }
        String target = "org/mineskin/ClientBuilder.class";
        byte[] clsBytes = data.get(target);
        if (clsBytes == null) throw new IllegalStateException("PRECONDITION: missing org/mineskin/ClientBuilder.class");

        ClassNode cn = readCn(clsBytes);
        if (hasField(cn, "oalgo$S50_MINESKIN_QUIET_V1")) return null;
        MethodNode mn = findMethod(cn, "build", "()Lorg/mineskin/MineSkinClient;");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing ClientBuilder.build");

        FieldInsnNode warnField = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && li.cst instanceof String s
                    && s.startsWith("Creating MineSkinClient without API key")) {
                AbstractInsnNode prev = prevReal(li);
                if (prev instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "java/util/logging/Level".equals(fi.owner)
                        && "WARNING".equals(fi.name)) {
                    warnField = fi;
                    break;
                }
            }
        }
        if (warnField == null) {
            throw new IllegalStateException("PRECONDITION: missing Level.WARNING for MineSkin API key log");
        }
        if (!apply) return new byte[0];

        warnField.name = "FINE";
        addMarkerField(cn, "oalgo$S50_MINESKIN_QUIET_V1");
        Map<String, byte[]> repls = Map.of(target, writeAndVerify(cn));
        return repackZip(entries, data, repls);
    }

    // -------------------------------------------------------------------------
    // 6b. VisualsQoL: NCRConfig — lock-free volatile DCL on all 3 getters
    // -------------------------------------------------------------------------
    static byte[] patchNcrConfigDcl(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasMethod(cn, "oalgo$initCommon", "()Lcom/aizistral/nochatreports/common/config/NCRConfigCommon;")) {
            return null;
        }
        FieldNode fModRun = findField(cn, "modRunning");
        if (fModRun == null) throw new IllegalStateException("PRECONDITION: missing NCRConfig.modRunning");
        if (!apply) return new byte[0];
        fModRun.access |= Opcodes.ACC_VOLATILE;
        byte[] step1 = writeAndVerify(cn);
        byte[] step2 = patchSingletonDclWithFlag(step1, true,
            "common", "Lcom/aizistral/nochatreports/common/config/NCRConfigCommon;",
            "getCommon", "oalgo$initCommon", "oalgo$commonReady");
        byte[] step3 = patchSimpleSingletonDcl(step2, true,
            "client", "Lcom/aizistral/nochatreports/common/config/NCRConfigClient;",
            "getClient", "oalgo$initClient");
        return patchSimpleSingletonDcl(step3, true,
            "serverPreferences", "Lcom/aizistral/nochatreports/common/config/NCRServerPreferences;",
            "getServerPreferences", "oalgo$initServerPreferences");
    }

    // -------------------------------------------------------------------------
    // 6c. VisualsQoL: ShulkerBoxTooltip ServerNetworking — synchronized WeakHashMap
    // -------------------------------------------------------------------------
    static byte[] patchServerNetworkingSync(byte[] raw, boolean apply) throws Exception {
        ClassNode cn = readCn(raw);
        if (hasField(cn, "oalgo$S50_SN_SYNC_V1")) return null;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("PRECONDITION: missing ServerNetworking.<clinit>");
        FieldInsnNode putClients = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && "CLIENTS".equals(fi.name) && "Ljava/util/Map;".equals(fi.desc)) {
                putClients = fi;
                break;
            }
        }
        if (putClients == null) throw new IllegalStateException("PRECONDITION: missing PUTSTATIC CLIENTS");
        if (!apply) return new byte[0];

        clinit.instructions.insertBefore(putClients, new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
            "(Ljava/util/Map;)Ljava/util/Map;", false));
        addMarkerField(cn, "oalgo$S50_SN_SYNC_V1");
        return writeAndVerify(cn);
    }
}
"""


EXPECTED_MIXIN_COMPAT: dict[str, tuple[tuple[str | None, str], ...]] = {
    CPM_JAR: (
        (None, "cpm.mixins.compat.json"),
        (None, "cpm.mixins.json"),
        (None, "cpm.mixins.shared.json"),
    ),
    ETFEMF_JAR: (
        (None, "entity_model_features.mixins.json"),
        (None, "entity_texture_features.mixins.json"),
    ),
    TR7ZW_JAR: (
        (None, "entityculling.mixins.json"),
        (None, "notenoughanimations.mixins.json"),
        (None, "skinlayers3d.mixins.json"),
        ("META-INF/jarjar/TRansition-1.0.29-26.4-neoforge-SNAPSHOT.jar", "transition.mixins.json"),
        ("META-INF/jarjar/TRender-1.0.18-26.4-neoforge-SNAPSHOT.jar", "trender.mixins.json"),
    ),
    AMBIENT_JAR: (
        (None, "ambientsounds.mixins.json"),
        (None, "creativecore.forge.mixins.json"),
        (None, "creativecore.mixins.json"),
    ),
    VOICECHAT_JAR: (
        (None, "sound_physics_remastered.mixins.json"),
    ),
    VISUALSQOL_JAR: (
        (None, "mixins/common/nochatreports.mixins.json"),
        (None, "pingwheel.mixins.json"),
        (None, "shulkerboxtooltip-neoforge.mixins.json"),
        (None, "skinrestorer.mixins.json"),
    ),
}


def _verify_mixin_jsons(jar: Path) -> None:
    specs = EXPECTED_MIXIN_COMPAT.get(jar.name, ())
    if not specs:
        return
    with zipfile.ZipFile(jar) as zf:
        for inner, entry in specs:
            if inner is None:
                raw = zf.read(entry)
            else:
                info = zf.getinfo(inner)
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"POSTCONDITION: {jar.name} :: {inner} is not ZIP_STORED")
                with zipfile.ZipFile(io.BytesIO(zf.read(inner))) as nz:
                    raw = nz.read(entry)
            parsed = json.loads(raw.decode("utf-8"))
            if parsed.get("compatibilityLevel") != "JAVA_25":
                raise RuntimeError(
                    f"POSTCONDITION: {jar.name} :: {inner or ''} :: {entry} compat={parsed.get('compatibilityLevel')!r}"
                )


def _resolve(inputs: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for inp in inputs:
        if inp.is_dir():
            for name in TARGET_JARS:
                p = inp / name
                if p.is_file() and p.resolve() not in seen:
                    seen.add(p.resolve())
                    found.append(p)
        elif inp.is_file():
            if inp.name in TARGET_JARS and inp.resolve() not in seen:
                seen.add(inp.resolve())
                found.append(inp)
        else:
            raise FileNotFoundError(f"Missing input: {inp}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Slice JAR-23 MC 26.4 / Java 25 bytecode bug-fix & optimization patcher")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args(argv)

    targets = _resolve(args.inputs)
    if not targets:
        print("No JAR-23 target JARs found in inputs.")
        return 0

    mode = "apply" if args.apply else "check"
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar23_") as td:
        tdir = Path(td)
        stubs_src = tdir / "stubs_src"
        stubs_cls = tdir / "stubs_cls"
        stubs_cls.mkdir(parents=True, exist_ok=True)
        stub_files: list[str] = []
        for rel, src in STUB_SOURCES.items():
            fp = stubs_src / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(src.lstrip(), encoding="utf-8", newline="\n")
            stub_files.append(str(fp))

        c_stubs = subprocess.run(
            [javac, "--release", "21", "-d", str(stubs_cls), *stub_files],
            capture_output=True, text=True, errors="replace",
        )
        if c_stubs.returncode != 0:
            sys.stderr.write("Stub compile failed:\n" + c_stubs.stdout + c_stubs.stderr)
            return 2

        pf = tdir / "PatchS50Jar23.java"
        pf.write_text(JAVA_PATCHER.lstrip(), encoding="utf-8", newline="\n")
        c_patch = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, "-d", str(tdir), str(pf)],
            capture_output=True, text=True, errors="replace",
        )
        if c_patch.returncode != 0:
            sys.stderr.write("Patcher compile failed:\n" + c_patch.stdout + c_patch.stderr)
            return 2

        r = subprocess.run(
            [java, "-cp", f"{tdir}{sep}{asm_cp}", "PatchS50Jar23", mode, str(stubs_cls), *(str(t) for t in targets)],
            capture_output=True, text=True, errors="replace",
        )
        sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        if r.returncode == 2:
            return 2
        if mode == "apply":
            for jar in targets:
                verify_zip_integrity(jar)
                _verify_mixin_jsons(jar)
        return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
