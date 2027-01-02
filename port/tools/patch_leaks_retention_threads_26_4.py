#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 7 root-cause retention,
CampoEstelar Vec3 allocs, TaCZ 15-thread pool, and SoundPhysics EFX leaks (MC 26.4 / Java 25).

Covers 12 target JARs (0% overlap with w07-gpu-native-leaks, w07-saveddata-tick,
w07-worldgen-logs, w07-lithium-alloc, w04-patches; skips KairaVK & Veil):
  1. Gnetum-4.8.0+26.4.1-neoforge.jar (L-09):
     EventListenerHelper.invalid & mapModId backed by weak-identity ReferenceSet /
     Reference2ObjectMap (preserving exact field types & tryGetModId for KairaVK compat).
  2. Immersive-Suite-26.4.jar (L-01):
     InterfaceEventsEntityRendering.onIVCameraSetup clears static mcPlayer = null.
  3. SuperMartijn642-Suite-26.4.jar (L-03):
     EntangledBlockItemModel$1.submit wraps in try/finally calling entity.setLevel(null).
  4. Draconic-Suite-26.4.jar (L-04):
     GuiEntityRenderer.entityCache & MobSoul$Client (MobSoul.renderEntityMap) track
     WeakReference<Level>, clear on level mismatch, and clear on LevelEvent.Unload.
  5. celestech-26.4.jar (L-08, C3):
     RelojCamara.nivel cleared when mc.level == null & on LoggingOut;
     EfectosCohete.nivelVisto/ESTADOS/ACTIVAS cleared on LoggingOut & null level;
     CampoEstelar.pintar + DibujoCielo$Sprites + OalgoSkyPerf eliminate per-star Vec3 allocs
     (14.04% UI allocs!) via primitive float (wx, wy, wz) fast path.
  6. FancyMenu-Suite-26.4.jar (L-11, L-30):
     CustomizationOverlay.overlayMenuBarScreen backed by WeakReference<Screen> + cleared on
     CloseScreenEvent; 6 static placeholder/profile caches (+ 2 pending maps) bounded to LRU 512.
  7. Firearms-Suite-26.4.jar (L-05, L-25, L-27):
     JEGN GunAttackGoal.SHARED_ROUTE_CACHE (WeakHashMap + unload/stop clear),
     PatrolEncounterManager.ACTIVE_PATROLS (unload/stop clear + bossBar cleanup),
     FactionRaidManager.ACTIVE_RAIDS (unload/stop clear) hooked via FactionEventTicker;
     NTGL ClientMeleeHandler.TRACKER_MAP (ConcurrentHashMap + prune + LoggingOut/Unload/Leave),
     EntityReloadTracker.RELOAD_TRACKER_MAP (prune + Leave/Unload/ServerStopped),
     EntityEvents.PLAYER_MODIFIERS (ConcurrentHashMap + Death/Leave/Logout/ServerStopped).
  8. neruina-3.3.5+26.4-neoforge.jar (L-06):
     PersitanceHandler.level backed by WeakReference<ServerLevel> (strong field always null).
  9. TechPower-Suite-26.4.jar (L-07 ONLY):
     GlobalVariableManager.overworld backed by WeakReference<ServerLevel> + cleared on
     ServerStoppedEvent in GlobalVariableManager$Listener.
 10. IronsSpellbooks-Suite-26.4.jar (L-13 ONLY):
     GenerateSiteData.generateRecipeData nulls static level in finally on all exits.
 11. TaCZ-Suite-26.4.jar (L-23, L-32):
     SecondOrderDynamics: volatile stop, daemon named ThreadFactory (no 15-thread eager warmup),
     adaptive sleep (100ms when mc.level==null, 50ms when paused, 6ms in-game);
     FirstPersonRenderGunEvent: call .stop() before overwriting SWITCH_VIEW_DYNAMICS;
     LocalPlayerDataHolder: daemon named ThreadFactory for SCHEDULED_EXECUTOR_SERVICE;
     TaczRenderTypes + ReloadResourceEvent: clear CACHE & TEXTURE_CACHE on block atlas reload.
 12. VoiceChat-Suite-26.4.jar (L-26):
     SoundPhysics: delete prior OpenAL EFX handles on setupEFX() re-entry, refresh primaryCtx,
     and evict + delete handles on context destruction via LibraryMixin.@Inject(cleanup HEAD).

Usage:
  python port/tools/patch_leaks_retention_threads_26_4.py --check --mods <mods_dir>
  python port/tools/patch_leaks_retention_threads_26_4.py --apply --mods <mods_dir>
  python port/tools/patch_leaks_retention_threads_26_4.py --check <jar_or_dir>...
  python port/tools/patch_leaks_retention_threads_26_4.py --apply <jar_or_dir>...

Exit codes:
  0  all present target JARs patched / already patched
  1  one or more target JARs unpatched (--check)
  2  error / no target JARs found / invalid JAR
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)

TARGET_JARS: tuple[str, ...] = (
    "Gnetum-4.8.0+26.4.1-neoforge.jar",
    "Immersive-Suite-26.4.jar",
    "SuperMartijn642-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "celestech-26.4.jar",
    "FancyMenu-Suite-26.4.jar",
    "Firearms-Suite-26.4.jar",
    "neruina-3.3.5+26.4-neoforge.jar",
    "TechPower-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "TaCZ-Suite-26.4.jar",
    "VoiceChat-Suite-26.4.jar",
)

# Minimal compile-time stubs (never shipped into JARs unless listed in EMITTED_CLASSES).
STUB_SOURCES: dict[str, str] = {
    # --- FastUtil stubs ---
    "it/unimi/dsi/fastutil/objects/ObjectIterator.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Iterator;
public interface ObjectIterator<K> extends Iterator<K> {}
""",
    "it/unimi/dsi/fastutil/objects/ObjectIterators.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Iterator;
public final class ObjectIterators {
    public static <K> ObjectIterator<K> asObjectIterator(Iterator<K> i) { throw new AssertionError(); }
}
""",
    "it/unimi/dsi/fastutil/objects/ObjectCollection.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Collection;
public interface ObjectCollection<K> extends Collection<K> {
    @Override ObjectIterator<K> iterator();
}
""",
    "it/unimi/dsi/fastutil/objects/ObjectSet.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Set;
public interface ObjectSet<K> extends ObjectCollection<K>, Set<K> {}
""",
    "it/unimi/dsi/fastutil/objects/AbstractObjectCollection.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.AbstractCollection;
public abstract class AbstractObjectCollection<K> extends AbstractCollection<K> implements ObjectCollection<K> {}
""",
    "it/unimi/dsi/fastutil/objects/AbstractObjectSet.java": r"""
package it.unimi.dsi.fastutil.objects;
public abstract class AbstractObjectSet<K> extends AbstractObjectCollection<K> implements ObjectSet<K> {}
""",
    "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet.java": r"""
package it.unimi.dsi.fastutil.objects;
public class ObjectOpenHashSet<K> extends AbstractObjectSet<K> {
    public ObjectOpenHashSet() {}
    public ObjectOpenHashSet(int expected) {}
    @Override public int size() { return 0; }
    @Override public ObjectIterator<K> iterator() { return null; }
    @Override public boolean add(K k) { return false; }
}
""",
    "it/unimi/dsi/fastutil/objects/ReferenceCollection.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Collection;
public interface ReferenceCollection<K> extends Collection<K> {
    @Override ObjectIterator<K> iterator();
}
""",
    "it/unimi/dsi/fastutil/objects/ReferenceSet.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Set;
public interface ReferenceSet<K> extends ReferenceCollection<K>, Set<K> {}
""",
    "it/unimi/dsi/fastutil/objects/AbstractReferenceCollection.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.AbstractCollection;
public abstract class AbstractReferenceCollection<K> extends AbstractCollection<K> implements ReferenceCollection<K> {}
""",
    "it/unimi/dsi/fastutil/objects/AbstractReferenceSet.java": r"""
package it.unimi.dsi.fastutil.objects;
public abstract class AbstractReferenceSet<K> extends AbstractReferenceCollection<K> implements ReferenceSet<K> {}
""",
    "it/unimi/dsi/fastutil/objects/Reference2ObjectFunction.java": r"""
package it.unimi.dsi.fastutil.objects;
public interface Reference2ObjectFunction<K, V> {
    V get(Object key);
    V put(K key, V value);
    V remove(Object key);
    boolean containsKey(Object key);
    int size();
    void clear();
    void defaultReturnValue(V rv);
    V defaultReturnValue();
}
""",
    "it/unimi/dsi/fastutil/objects/AbstractReference2ObjectFunction.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.io.Serializable;
public abstract class AbstractReference2ObjectFunction<K, V> implements Reference2ObjectFunction<K, V>, Serializable {
    protected V defRetValue;
    @Override public void defaultReturnValue(V rv) { this.defRetValue = rv; }
    @Override public V defaultReturnValue() { return this.defRetValue; }
}
""",
    "it/unimi/dsi/fastutil/objects/Reference2ObjectMap.java": r"""
package it.unimi.dsi.fastutil.objects;
import java.util.Map;
public interface Reference2ObjectMap<K, V> extends Reference2ObjectFunction<K, V>, Map<K, V> {
    interface Entry<K, V> extends Map.Entry<K, V> {}
    ObjectSet<Entry<K, V>> reference2ObjectEntrySet();
}
""",
    "it/unimi/dsi/fastutil/objects/AbstractReference2ObjectMap.java": r"""
package it.unimi.dsi.fastutil.objects;
public abstract class AbstractReference2ObjectMap<K, V> extends AbstractReference2ObjectFunction<K, V> implements Reference2ObjectMap<K, V> {
    public static class BasicEntry<K, V> implements Reference2ObjectMap.Entry<K, V> {
        protected K key;
        protected V value;
        public BasicEntry(K key, V value) { this.key = key; this.value = value; }
        @Override public K getKey() { return key; }
        @Override public V getValue() { return value; }
        @Override public V setValue(V value) { throw new UnsupportedOperationException(); }
    }
    @Override public boolean isEmpty() { return size() == 0; }
    @Override public boolean containsValue(Object value) { return false; }
    @Override public void putAll(java.util.Map<? extends K, ? extends V> m) {}
    @Override public ReferenceSet<K> keySet() { return null; }
    @Override public ObjectCollection<V> values() { return null; }
    @Override public java.util.Set<java.util.Map.Entry<K, V>> entrySet() { return null; }
}
""",

    # --- Minecraft / Mojang / LWJGL / NeoForge / Mixin stubs ---
    "com/mojang/datafixers/util/Pair.java": r"""
package com.mojang.datafixers.util;
public class Pair<F, S> {
    public F getFirst() { return null; }
    public S getSecond() { return null; }
}
""",
    "com/mojang/blaze3d/vertex/PoseStack.java": r"""
package com.mojang.blaze3d.vertex;
public class PoseStack {}
""",
    "net/minecraft/nbt/CompoundTag.java": r"""
package net.minecraft.nbt;
public class CompoundTag {}
""",
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public final class Identifier {}
""",
    "net/minecraft/world/phys/Vec3.java": r"""
package net.minecraft.world.phys;
public class Vec3 {
    public final double x = 0, y = 0, z = 0;
}
""",
    "net/minecraft/world/level/LevelReader.java": r"""
package net.minecraft.world.level;
public interface LevelReader {
    boolean isClientSide();
}
""",
    "net/minecraft/world/level/LevelAccessor.java": r"""
package net.minecraft.world.level;
public interface LevelAccessor extends LevelReader {}
""",
    "net/minecraft/world/level/Level.java": r"""
package net.minecraft.world.level;
public abstract class Level implements LevelAccessor {
    @Override public boolean isClientSide() { return false; }
}
""",
    "net/minecraft/client/multiplayer/ClientLevel.java": r"""
package net.minecraft.client.multiplayer;
import net.minecraft.world.level.Level;
public class ClientLevel extends Level {}
""",
    "net/minecraft/server/level/ServerLevel.java": r"""
package net.minecraft.server.level;
import net.minecraft.world.level.Level;
public class ServerLevel extends Level {}
""",
    "net/minecraft/server/level/ServerBossEvent.java": r"""
package net.minecraft.server.level;
public class ServerBossEvent {
    public void removeAllPlayers() {}
}
""",
    "net/minecraft/world/entity/Entity.java": r"""
package net.minecraft.world.entity;
import java.util.UUID;
import net.minecraft.world.level.Level;
public abstract class Entity {
    public boolean isRemoved() { return false; }
    public Level level() { return null; }
    public UUID getUUID() { return null; }
}
""",
    "net/minecraft/world/entity/LivingEntity.java": r"""
package net.minecraft.world.entity;
public abstract class LivingEntity extends Entity {}
""",
    "net/minecraft/world/entity/player/Player.java": r"""
package net.minecraft.world.entity.player;
import net.minecraft.world.entity.LivingEntity;
public abstract class Player extends LivingEntity {}
""",
    "net/minecraft/server/level/ServerPlayer.java": r"""
package net.minecraft.server.level;
import net.minecraft.world.entity.player.Player;
public class ServerPlayer extends Player {}
""",
    "net/minecraft/world/InteractionHand.java": r"""
package net.minecraft.world;
public enum InteractionHand { MAIN_HAND, OFF_HAND }
""",
    "net/minecraft/client/Minecraft.java": r"""
package net.minecraft.client;
import net.minecraft.client.multiplayer.ClientLevel;
public class Minecraft {
    public ClientLevel level;
    public static Minecraft getInstance() { return null; }
}
""",
    "net/minecraft/client/gui/screens/Screen.java": r"""
package net.minecraft.client.gui.screens;
public abstract class Screen {}
""",
    "net/minecraft/client/renderer/SubmitNodeCollector.java": r"""
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
    "net/neoforged/bus/api/Event.java": r"""
package net.neoforged.bus.api;
public abstract class Event {}
""",
    "net/neoforged/bus/api/SubscribeEvent.java": r"""
package net.neoforged.bus.api;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface SubscribeEvent {}
""",
    "net/neoforged/bus/api/IEventBus.java": r"""
package net.neoforged.bus.api;
import java.util.function.Consumer;
public interface IEventBus {
    <T extends Event> void addListener(Class<T> eventType, Consumer<T> consumer);
}
""",
    "net/neoforged/neoforge/common/NeoForge.java": r"""
package net.neoforged.neoforge.common;
import net.neoforged.bus.api.IEventBus;
public class NeoForge {
    public static final IEventBus EVENT_BUS = null;
}
""",
    "net/neoforged/neoforge/event/level/LevelEvent.java": r"""
package net.neoforged.neoforge.event.level;
import net.minecraft.world.level.LevelAccessor;
import net.neoforged.bus.api.Event;
public abstract class LevelEvent extends Event {
    public LevelAccessor getLevel() { return null; }
    public static class Unload extends LevelEvent {}
}
""",
    "net/neoforged/neoforge/event/server/ServerStoppedEvent.java": r"""
package net.neoforged.neoforge.event.server;
import net.neoforged.bus.api.Event;
public class ServerStoppedEvent extends Event {}
""",
    "net/neoforged/neoforge/client/event/ClientPlayerNetworkEvent.java": r"""
package net.neoforged.neoforge.client.event;
import net.neoforged.bus.api.Event;
public abstract class ClientPlayerNetworkEvent extends Event {
    public static class LoggingOut extends ClientPlayerNetworkEvent {}
}
""",
    "net/neoforged/neoforge/event/entity/EntityEvent.java": r"""
package net.neoforged.neoforge.event.entity;
import net.minecraft.world.entity.Entity;
import net.neoforged.bus.api.Event;
public abstract class EntityEvent extends Event {
    public Entity getEntity() { return null; }
}
""",
    "net/neoforged/neoforge/event/entity/EntityLeaveLevelEvent.java": r"""
package net.neoforged.neoforge.event.entity;
import net.minecraft.world.level.Level;
public class EntityLeaveLevelEvent extends EntityEvent {
    public Level getLevel() { return null; }
}
""",
    "net/neoforged/neoforge/event/entity/player/PlayerEvent.java": r"""
package net.neoforged.neoforge.event.entity.player;
import net.minecraft.world.entity.player.Player;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.neoforge.event.entity.EntityEvent;
public abstract class PlayerEvent extends EntityEvent {
    @Override public Player getEntity() { return null; }
    public static class PlayerLoggedOutEvent extends PlayerEvent {
        @Override public ServerPlayer getEntity() { return null; }
    }
}
""",
    "org/lwjgl/openal/ALC10.java": r"""
package org.lwjgl.openal;
public class ALC10 {
    public static long alcGetCurrentContext() { return 0L; }
}
""",
    "org/lwjgl/openal/EXTEfx.java": r"""
package org.lwjgl.openal;
public class EXTEfx {
    public static final int AL_EFFECTSLOT_EFFECT = 0x0001;
    public static boolean alIsAuxiliaryEffectSlot(int slot) { return false; }
    public static void alAuxiliaryEffectSloti(int slot, int param, int value) {}
    public static void alDeleteAuxiliaryEffectSlots(int slot) {}
    public static boolean alIsEffect(int effect) { return false; }
    public static void alDeleteEffects(int effect) {}
    public static boolean alIsFilter(int filter) { return false; }
    public static void alDeleteFilters(int filter) {}
}
""",
    "org/spongepowered/asm/mixin/Shadow.java": r"""
package org.spongepowered.asm.mixin;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface Shadow {}
""",
    "org/spongepowered/asm/mixin/injection/At.java": r"""
package org.spongepowered.asm.mixin.injection;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface At {
    String value();
}
""",
    "org/spongepowered/asm/mixin/injection/Inject.java": r"""
package org.spongepowered.asm.mixin.injection;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface Inject {
    String[] method();
    At[] at();
}
""",
    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo.java": r"""
package org.spongepowered.asm.mixin.injection.callback;
public class CallbackInfo {}
""",

    # --- Mod-specific stubs for transplanted methods ---
    "com/supermartijn642/entangled/EntangledBlockEntity.java": r"""
package com.supermartijn642.entangled;
import net.minecraft.world.level.Level;
public class EntangledBlockEntity {
    public void setLevel(Level level) {}
}
""",
    "com/supermartijn642/entangled/EntangledBlockItemModel_1_Stub.java": r"""
package com.supermartijn642.entangled;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.nbt.CompoundTag;
class EntangledBlockItemModel_1_Stub {
    static EntangledBlockEntity entity;
    private void oalgo$submitOrig(CompoundTag data, PoseStack poseStack, SubmitNodeCollector output,
                                  int combinedLight, int combinedOverlay, boolean hasFoil, int k) {}
    public void submit(CompoundTag data, PoseStack poseStack, SubmitNodeCollector output,
                       int combinedLight, int combinedOverlay, boolean hasFoil, int k) {
        try {
            this.oalgo$submitOrig(data, poseStack, output, combinedLight, combinedOverlay, hasFoil, k);
        } finally {
            EntangledBlockEntity e = entity;
            if (e != null) {
                e.setLevel(null);
            }
        }
    }
}
""",
    "codechicken/lib/gui/modular/elements/GuiEntityRenderer.java": r"""
package codechicken.lib.gui.modular.elements;
import java.lang.ref.WeakReference;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.LevelEvent;
public class GuiEntityRenderer {
    private static final Map<Identifier, Entity> entityCache = null;
    private static volatile WeakReference<Level> oalgo$cachedLevel;
    private static volatile boolean oalgo$unloadHooked;
    public Minecraft mc() { return null; }
    private static void oalgo$registerUnloadHook() {
        if (oalgo$unloadHooked) return;
        oalgo$unloadHooked = true;
        try {
            NeoForge.EVENT_BUS.addListener(LevelEvent.Unload.class, GuiEntityRenderer::oalgo$onLevelUnload);
        } catch (Throwable ignored) {}
    }
    private static void oalgo$onLevelUnload(LevelEvent.Unload event) {
        if (event != null && event.getLevel() != null && event.getLevel().isClientSide()) {
            oalgo$cachedLevel = null;
            entityCache.clear();
        }
    }
    private static void oalgo$syncCacheLevel(Level cur) {
        if (cur == null) {
            oalgo$cachedLevel = null;
            if (!entityCache.isEmpty()) entityCache.clear();
            return;
        }
        WeakReference<Level> ref = oalgo$cachedLevel;
        if (ref == null || ref.get() != cur) {
            oalgo$cachedLevel = new WeakReference<>(cur);
            if (!entityCache.isEmpty()) entityCache.clear();
        }
    }
    private void oalgo$syncCacheFromMc() {
        Minecraft m = this.mc();
        oalgo$syncCacheLevel(m != null ? m.level : null);
    }
}
""",
    "com/brandon3055/draconicevolution/items/MobSoul.java": r"""
package com.brandon3055.draconicevolution.items;
import java.lang.ref.WeakReference;
import java.util.Map;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.LevelEvent;
public class MobSoul {
    private static final Map<Identifier, Entity> renderEntityMap = null;
    static final class Client {
        private static volatile WeakReference<Level> oalgo$cachedLevel;
        private static volatile boolean oalgo$unloadHooked;
        static void oalgo$registerUnloadHook() {
            if (oalgo$unloadHooked) return;
            oalgo$unloadHooked = true;
            try {
                NeoForge.EVENT_BUS.addListener(LevelEvent.Unload.class, Client::oalgo$onLevelUnload);
            } catch (Throwable ignored) {}
        }
        private static void oalgo$onLevelUnload(LevelEvent.Unload event) {
            if (event != null && event.getLevel() != null && event.getLevel().isClientSide()) {
                oalgo$cachedLevel = null;
                MobSoul.renderEntityMap.clear();
            }
        }
        static void oalgo$syncCacheLevel(Level cur) {
            if (cur == null) {
                oalgo$cachedLevel = null;
                if (!MobSoul.renderEntityMap.isEmpty()) MobSoul.renderEntityMap.clear();
                return;
            }
            WeakReference<Level> ref = oalgo$cachedLevel;
            if (ref == null || ref.get() != cur) {
                oalgo$cachedLevel = new WeakReference<>(cur);
                if (!MobSoul.renderEntityMap.isEmpty()) MobSoul.renderEntityMap.clear();
            }
        }
    }
}
""",
    "com/crist/celestech/cliente/supernova/RelojCamara.java": r"""
package com.crist.celestech.cliente.supernova;
import net.minecraft.world.level.Level;
public final class RelojCamara {
    private static Level nivel;
    public static synchronized void oalgo$clearLevel() {
        nivel = null;
    }
}
""",
    "com/crist/celestech/cliente/plataforma/ParticulaCohete.java": r"""
package com.crist.celestech.cliente.plataforma;
public class ParticulaCohete {
    public static int vivas;
}
""",
    "com/crist/celestech/cliente/plataforma/EfectosCohete.java": r"""
package com.crist.celestech.cliente.plataforma;
import java.util.List;
import java.util.Map;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.LevelEvent;
public final class EfectosCohete {
    private static final Map<Object, Object> ESTADOS = null;
    private static final List<Object> ACTIVAS = null;
    private static Level nivelVisto;
    private static volatile boolean oalgo$unloadHooked;
    public static void oalgo$clearLevel() {
        nivelVisto = null;
        ParticulaCohete.vivas = 0;
        if (ESTADOS != null) ESTADOS.clear();
        if (ACTIVAS != null) ACTIVAS.clear();
    }
    private static void oalgo$registerUnloadHook() {
        if (oalgo$unloadHooked) return;
        oalgo$unloadHooked = true;
        try {
            NeoForge.EVENT_BUS.addListener(LevelEvent.Unload.class, EfectosCohete::oalgo$onLevelUnload);
        } catch (Throwable ignored) {}
    }
    private static void oalgo$onLevelUnload(LevelEvent.Unload event) {
        if (event != null && event.getLevel() != null && event.getLevel().isClientSide()) {
            oalgo$clearLevel();
        }
    }
}
""",
    "com/crist/celestech/cliente/comun/CompatShaders.java": r"""
package com.crist.celestech.cliente.comun;
public final class CompatShaders {
    public static boolean packActivo() { return false; }
}
""",
    "com/crist/celestech/cliente/cielo/TexturasCielo.java": r"""
package com.crist.celestech.cliente.cielo;
public final class TexturasCielo {
    public enum Textura { ESTRELLA_SUAVE, OCHO_PUNTAS, ESTRELLA_GRANDE, SEIS_PUNTAS, ESTRELLA, PUNTO }
    public static final class Clave {}
}
""",
    "com/crist/celestech/cliente/cielo/OalgoSkyPerf.java": r"""
package com.crist.celestech.cliente.cielo;
import net.minecraft.world.phys.Vec3;
public final class OalgoSkyPerf {
    public static final class Capa {}
    public static void oalgo$ponerFlatXYZ(
            Capa capa, TexturasCielo.Textura tex, long claveKey, TexturasCielo.Clave clave,
            Vec3 unused, float dx, float dy, float tam, float stretch, float rot,
            int color, float alpha, float curva, boolean compensar,
            float wx, float wy, float wz) {}
}
""",
    "com/crist/celestech/cliente/cielo/DibujoCielo.java": r"""
package com.crist.celestech.cliente.cielo;
public final class DibujoCielo {
    static final class Sprites {
        private float curva;
        private boolean compensar;
        OalgoSkyPerf.Capa oalgo$cur;
        void oalgo$ponerXYZ(TexturasCielo.Textura tex, float wx, float wy, float wz,
                            float dx, float dy, float tam, float stretch, float rot,
                            int color, float alpha) {
            OalgoSkyPerf.oalgo$ponerFlatXYZ(
                    this.oalgo$cur, tex, 0L, null, null,
                    dx, dy, tam, stretch, rot, color, alpha,
                    this.curva, this.compensar, wx, wy, wz);
        }
    }
}
""",
    "com/crist/celestech/cliente/cielo/CampoEstelar.java": r"""
package com.crist.celestech.cliente.cielo;
import com.crist.celestech.cliente.comun.CompatShaders;
import net.minecraft.world.phys.Vec3;
public final class CampoEstelar {
    private static float escalaZoom(float zoom) { return 1.0f; }
    private static void oalgo$pintarEstrellaXYZ(
            DibujoCielo.Sprites s, Vec3 unused,
            float dx, float dy, float mag, float inten, float brillo,
            int color, byte clase, float azar, float giro, float zoom,
            float wx, float wy, float wz) {
        boolean pack = CompatShaders.packActivo();
        if (mag < 1.3f) {
            float tam = (6.0f + 6.5f * brillo) * escalaZoom(zoom);
            if (!pack) {
                s.oalgo$ponerXYZ(TexturasCielo.Textura.ESTRELLA_SUAVE, wx, wy, wz, dx, dy, tam * 2.8f, 1.0f, 0.0f, color, inten * 0.24f);
            }
            s.oalgo$ponerXYZ(azar > 0.45f ? TexturasCielo.Textura.OCHO_PUNTAS : TexturasCielo.Textura.ESTRELLA_GRANDE,
                    wx, wy, wz, dx, dy, tam, 1.0f, giro, color, inten);
        } else if (mag < 3.2f) {
            float tam = (2.9f + 3.8f * brillo) * escalaZoom(zoom);
            if (!pack) {
                s.oalgo$ponerXYZ(TexturasCielo.Textura.ESTRELLA_SUAVE, wx, wy, wz, dx, dy, tam * 2.4f, 1.0f, 0.0f, color, inten * 0.2f);
            }
            s.oalgo$ponerXYZ((clase <= 2 && azar > 0.55f) ? TexturasCielo.Textura.SEIS_PUNTAS : TexturasCielo.Textura.ESTRELLA,
                    wx, wy, wz, dx, dy, tam, 1.0f, giro, color, inten);
        } else if (mag < 5.2f) {
            float tam = (1.9f + 2.6f * brillo) * escalaZoom(zoom);
            if (!pack) {
                s.oalgo$ponerXYZ(TexturasCielo.Textura.ESTRELLA_SUAVE, wx, wy, wz, dx, dy, tam, 1.0f, 0.0f, color, inten * 0.7f);
            }
            s.oalgo$ponerXYZ(TexturasCielo.Textura.PUNTO, wx, wy, wz, dx, dy, tam * 1.15f, 1.0f, 0.0f, color, inten);
        } else {
            float tam = (1.5f + 1.6f * brillo) * escalaZoom(zoom);
            s.oalgo$ponerXYZ(TexturasCielo.Textura.PUNTO, wx, wy, wz, dx, dy, tam, 1.0f, 0.0f, color, inten);
        }
    }
}
""",
    "de/keksuccino/fancymenu/util/event/acara/EventListener.java": r"""
package de.keksuccino.fancymenu.util.event.acara;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
@Retention(RetentionPolicy.RUNTIME)
public @interface EventListener {
    int priority() default 0;
}
""",
    "de/keksuccino/fancymenu/events/screen/CloseScreenEvent.java": r"""
package de.keksuccino.fancymenu.events.screen;
import net.minecraft.client.gui.screens.Screen;
public class CloseScreenEvent {
    public Screen getClosedScreen() { return null; }
    public Screen getNewScreen() { return null; }
}
""",
    "de/keksuccino/fancymenu/customization/overlay/CustomizationOverlay.java": r"""
package de.keksuccino.fancymenu.customization.overlay;
import java.lang.ref.WeakReference;
import de.keksuccino.fancymenu.events.screen.CloseScreenEvent;
import de.keksuccino.fancymenu.util.event.acara.EventListener;
import net.minecraft.client.gui.screens.Screen;
public class CustomizationOverlay {
    private static Screen overlayMenuBarScreen;
    private static volatile WeakReference<Screen> oalgo$overlayMenuBarScreenRef;
    private static void oalgo$setOverlayMenuBarScreen(Screen screen) {
        overlayMenuBarScreen = null;
        oalgo$overlayMenuBarScreenRef = (screen != null) ? new WeakReference<>(screen) : null;
    }
    private static Screen oalgo$getOverlayMenuBarScreen() {
        WeakReference<Screen> ref = oalgo$overlayMenuBarScreenRef;
        return ref != null ? ref.get() : null;
    }
    @EventListener
    public void oalgo$onCloseScreen(CloseScreenEvent event) {
        if (event == null) return;
        Screen next = event.getNewScreen();
        Screen closed = event.getClosedScreen();
        if (next == null || (closed != null && closed == oalgo$getOverlayMenuBarScreen())) {
            oalgo$setOverlayMenuBarScreen(null);
        }
    }
}
""",
    "ttv/migami/jeg/entity/ai/GunAttackGoal.java": r"""
package ttv.migami.jeg.entity.ai;
import java.util.Collections;
import java.util.Map;
import java.util.WeakHashMap;
import net.minecraft.server.level.ServerLevel;
public class GunAttackGoal {
    private static final Map<ServerLevel, Map<String, Object>> SHARED_ROUTE_CACHE = null;
    private static Map<ServerLevel, Map<String, Object>> oalgo$newSharedRouteCache() {
        return Collections.synchronizedMap(new WeakHashMap<>());
    }
    public static void oalgo$onLevelUnload(ServerLevel level) {
        if (level != null) {
            SHARED_ROUTE_CACHE.remove(level);
        }
    }
    public static void oalgo$clearAll() {
        SHARED_ROUTE_CACHE.clear();
    }
}
""",
    "ttv/migami/jeg/faction/patrol/PatrolEncounterManager.java": r"""
package ttv.migami.jeg.faction.patrol;
import java.util.List;
import java.util.Map;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
public final class PatrolEncounterManager {
    static final class PatrolContext {
        private final ServerBossEvent bossBar = null;
    }
    private static final Map<ServerLevel, List<PatrolContext>> ACTIVE_PATROLS = null;
    public static void oalgo$onLevelUnload(ServerLevel level) {
        if (level == null) return;
        List<PatrolContext> list = ACTIVE_PATROLS.remove(level);
        if (list != null) {
            for (PatrolContext ctx : list) {
                if (ctx != null && ctx.bossBar != null) {
                    ctx.bossBar.removeAllPlayers();
                }
            }
            list.clear();
        }
    }
    public static void oalgo$clearAll() {
        for (List<PatrolContext> list : ACTIVE_PATROLS.values()) {
            if (list != null) {
                for (PatrolContext ctx : list) {
                    if (ctx != null && ctx.bossBar != null) {
                        ctx.bossBar.removeAllPlayers();
                    }
                }
                list.clear();
            }
        }
        ACTIVE_PATROLS.clear();
    }
}
""",
    "ttv/migami/jeg/faction/raid/FactionRaidManager.java": r"""
package ttv.migami.jeg.faction.raid;
import java.util.List;
import java.util.Map;
import net.minecraft.server.level.ServerLevel;
public final class FactionRaidManager {
    private static final Map<ServerLevel, List<Object>> ACTIVE_RAIDS = null;
    public static void oalgo$onLevelUnload(ServerLevel level) {
        if (level != null) {
            ACTIVE_RAIDS.remove(level);
        }
    }
    public static void oalgo$clearAll() {
        ACTIVE_RAIDS.clear();
    }
}
""",
    "ttv/migami/jeg/event/FactionEventTicker.java": r"""
package ttv.migami.jeg.event;
import net.minecraft.server.level.ServerLevel;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import ttv.migami.jeg.entity.ai.GunAttackGoal;
import ttv.migami.jeg.faction.patrol.PatrolEncounterManager;
import ttv.migami.jeg.faction.raid.FactionRaidManager;
public final class FactionEventTicker {
    @SubscribeEvent
    public static void oalgo$onLevelUnload(LevelEvent.Unload event) {
        if (event != null && event.getLevel() instanceof ServerLevel sl) {
            GunAttackGoal.oalgo$onLevelUnload(sl);
            PatrolEncounterManager.oalgo$onLevelUnload(sl);
            FactionRaidManager.oalgo$onLevelUnload(sl);
        }
    }
    @SubscribeEvent
    public static void oalgo$onServerStopped(ServerStoppedEvent event) {
        GunAttackGoal.oalgo$clearAll();
        PatrolEncounterManager.oalgo$clearAll();
        FactionRaidManager.oalgo$clearAll();
    }
}
""",
    "com/nukateam/ntgl/client/util/handler/ClientMeleeHandler.java": r"""
package com.nukateam.ntgl.client.util.handler;
import java.util.Iterator;
import java.util.Map;
import com.mojang.datafixers.util.Pair;
import net.minecraft.client.Minecraft;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
public class ClientMeleeHandler {
    private static final Map<Pair<LivingEntity, InteractionHand>, Object> TRACKER_MAP = null;
    private static void oalgo$pruneStaleTrackers() {
        if (TRACKER_MAP.isEmpty()) return;
        Minecraft mc = Minecraft.getInstance();
        Level cur = (mc != null) ? mc.level : null;
        if (cur == null) {
            TRACKER_MAP.clear();
            return;
        }
        Iterator<Pair<LivingEntity, InteractionHand>> it = TRACKER_MAP.keySet().iterator();
        while (it.hasNext()) {
            Pair<LivingEntity, InteractionHand> p = it.next();
            LivingEntity e = (p != null) ? p.getFirst() : null;
            if (e == null || e.isRemoved() || e.level() != cur) {
                it.remove();
            }
        }
    }
    @SubscribeEvent
    public static void oalgo$onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        TRACKER_MAP.clear();
    }
    @SubscribeEvent
    public static void oalgo$onLevelUnload(LevelEvent.Unload event) {
        if (event != null && event.getLevel() != null && event.getLevel().isClientSide()) {
            TRACKER_MAP.clear();
        }
    }
    @SubscribeEvent
    public static void oalgo$onEntityLeave(EntityLeaveLevelEvent event) {
        if (event == null || TRACKER_MAP.isEmpty()) return;
        Entity ent = event.getEntity();
        if (ent == null) return;
        Iterator<Pair<LivingEntity, InteractionHand>> it = TRACKER_MAP.keySet().iterator();
        while (it.hasNext()) {
            Pair<LivingEntity, InteractionHand> p = it.next();
            if (p != null && p.getFirst() == ent) {
                it.remove();
            }
        }
    }
}
""",
    "com/nukateam/ntgl/common/util/trackers/EntityReloadTracker.java": r"""
package com.nukateam.ntgl.common.util.trackers;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.Map;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
public class EntityReloadTracker {
    private static final Map<LivingEntity, EntityReloadTracker> RELOAD_TRACKER_MAP = null;
    private static final ArrayList<LivingEntity> FOR_REMOVE = null;
    private static void oalgo$pruneRemoved() {
        if (RELOAD_TRACKER_MAP.isEmpty()) return;
        Iterator<LivingEntity> it = RELOAD_TRACKER_MAP.keySet().iterator();
        while (it.hasNext()) {
            LivingEntity e = it.next();
            if (e == null || e.isRemoved()) {
                it.remove();
            }
        }
    }
    @SubscribeEvent
    public static void oalgo$onEntityLeave(EntityLeaveLevelEvent event) {
        if (event != null && !RELOAD_TRACKER_MAP.isEmpty()) {
            Entity e = event.getEntity();
            if (e != null) {
                RELOAD_TRACKER_MAP.remove(e);
            }
        }
    }
    @SubscribeEvent
    public static void oalgo$onLevelUnload(LevelEvent.Unload event) {
        if (event == null || RELOAD_TRACKER_MAP.isEmpty()) return;
        Object unloaded = event.getLevel();
        Iterator<LivingEntity> it = RELOAD_TRACKER_MAP.keySet().iterator();
        while (it.hasNext()) {
            LivingEntity e = it.next();
            if (e == null || e.isRemoved() || e.level() == unloaded) {
                it.remove();
            }
        }
    }
    @SubscribeEvent
    public static void oalgo$onServerStopped(ServerStoppedEvent event) {
        RELOAD_TRACKER_MAP.clear();
        FOR_REMOVE.clear();
    }
}
""",
    "com/nukateam/ntgl/common/handlers/EntityEvents.java": r"""
package com.nukateam.ntgl.common.handlers;
import java.util.Map;
import java.util.UUID;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
public class EntityEvents {
    public static Map<UUID, Object> PLAYER_MODIFIERS = null;
    private static void oalgo$removeEntityModifier(Entity entity) {
        if (entity != null && PLAYER_MODIFIERS != null) {
            PLAYER_MODIFIERS.remove(entity.getUUID());
        }
    }
    @SubscribeEvent
    public static void oalgo$onPlayerLoggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event != null) {
            oalgo$removeEntityModifier(event.getEntity());
        }
    }
    @SubscribeEvent
    public static void oalgo$onEntityLeave(EntityLeaveLevelEvent event) {
        if (event != null && event.getEntity() instanceof LivingEntity) {
            oalgo$removeEntityModifier(event.getEntity());
        }
    }
    @SubscribeEvent
    public static void oalgo$onServerStopped(ServerStoppedEvent event) {
        if (PLAYER_MODIFIERS != null) {
            PLAYER_MODIFIERS.clear();
        }
    }
}
""",
    "com/bawnorton/neruina/handler/PersitanceHandler.java": r"""
package com.bawnorton.neruina.handler;
import java.lang.ref.WeakReference;
import net.minecraft.server.level.ServerLevel;
public final class PersitanceHandler {
    private static ServerLevel level;
    private static volatile WeakReference<ServerLevel> oalgo$levelRef;
    private static void oalgo$setLevel(ServerLevel lv) {
        level = null;
        oalgo$levelRef = (lv != null) ? new WeakReference<>(lv) : null;
    }
    private static ServerLevel oalgo$getLevel() {
        WeakReference<ServerLevel> ref = oalgo$levelRef;
        return ref != null ? ref.get() : null;
    }
    public static void oalgo$clearLevel() {
        level = null;
        oalgo$levelRef = null;
    }
}
""",
    "me/desht/pneumaticcraft/common/variables/GlobalVariableManager.java": r"""
package me.desht.pneumaticcraft.common.variables;
import java.lang.ref.WeakReference;
import net.minecraft.server.level.ServerLevel;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
public class GlobalVariableManager {
    private static ServerLevel overworld;
    private static volatile WeakReference<ServerLevel> oalgo$overworldRef;
    private static void oalgo$setOverworld(ServerLevel lv) {
        overworld = null;
        oalgo$overworldRef = (lv != null) ? new WeakReference<>(lv) : null;
    }
    private static ServerLevel oalgo$getOverworld() {
        WeakReference<ServerLevel> ref = oalgo$overworldRef;
        return ref != null ? ref.get() : null;
    }
    public static void oalgo$clearOverworld() {
        overworld = null;
        oalgo$overworldRef = null;
    }
    public static class Listener {
        @SubscribeEvent
        public static void oalgo$onServerStopped(ServerStoppedEvent event) {
            GlobalVariableManager.oalgo$clearOverworld();
        }
    }
}
""",
    "com/tacz/guns/util/time/GunTime.java": r"""
package com.tacz.guns.util.time;
public final class GunTime {
    public static boolean shouldTick() { return true; }
}
""",
    "com/tacz/guns/util/math/SecondOrderDynamics.java": r"""
package com.tacz.guns.util.math;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.atomic.AtomicInteger;
import com.tacz.guns.util.time.GunTime;
import net.minecraft.client.Minecraft;
public class SecondOrderDynamics {
    public void stop() {}
    private static final AtomicInteger oalgo$threadSeq = new AtomicInteger(1);
    private static ScheduledExecutorService oalgo$createDaemonExecutor() {
        return Executors.newScheduledThreadPool(15, r -> {
            Thread t = new Thread(r, "TaCZ-SecondOrderDynamics-" + oalgo$threadSeq.getAndIncrement());
            t.setDaemon(true);
            return t;
        });
    }
    private static long oalgo$sleepMillis() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null) {
            return 100L;
        }
        if (!GunTime.shouldTick()) {
            return 50L;
        }
        return 6L;
    }
}
""",
    "com/tacz/guns/client/event/FirstPersonRenderGunEvent.java": r"""
package com.tacz.guns.client.event;
import com.tacz.guns.util.math.SecondOrderDynamics;
public class FirstPersonRenderGunEvent {
    private static SecondOrderDynamics SWITCH_VIEW_DYNAMICS;
    private static void oalgo$setSwitchViewDynamics(SecondOrderDynamics next) {
        SecondOrderDynamics prev = SWITCH_VIEW_DYNAMICS;
        if (prev != null && prev != next) {
            prev.stop();
        }
        SWITCH_VIEW_DYNAMICS = next;
    }
}
""",
    "com/tacz/guns/client/gameplay/LocalPlayerDataHolder.java": r"""
package com.tacz.guns.client.gameplay;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.atomic.AtomicInteger;
public class LocalPlayerDataHolder {
    private static final AtomicInteger oalgo$threadSeq = new AtomicInteger(1);
    private static ScheduledExecutorService oalgo$newDaemonScheduledPool(int corePoolSize) {
        return Executors.newScheduledThreadPool(corePoolSize, r -> {
            Thread t = new Thread(r, "TaCZ-LocalPlayerData-" + oalgo$threadSeq.getAndIncrement());
            t.setDaemon(true);
            return t;
        });
    }
}
""",
    "com/tacz/guns/client/renderer/TaczRenderTypes.java": r"""
package com.tacz.guns.client.renderer;
import java.util.Map;
public final class TaczRenderTypes {
    private static final Map<Object, Object> CACHE = null;
    private static final Map<Object, Object> TEXTURE_CACHE = null;
    public static void oalgo$clearCaches() {
        if (CACHE != null) CACHE.clear();
        if (TEXTURE_CACHE != null) TEXTURE_CACHE.clear();
    }
}
""",
    "com/sonicether/soundphysics/SoundPhysics.java": r"""
package com.sonicether.soundphysics;
import java.util.concurrent.ConcurrentHashMap;
import org.lwjgl.openal.ALC10;
import org.lwjgl.openal.EXTEfx;
public class SoundPhysics {
    private static volatile long oalgo$primaryCtx;
    private static volatile int[] oalgo$primaryEfx;
    private static final ConcurrentHashMap oalgo$efxByCtx = null;

    private static void oalgo$deleteEfxHandles(int[] old) {
        if (old == null || old.length < 14) return;
        try {
            if (ALC10.alcGetCurrentContext() == 0L) return;
            for (int i = 1; i <= 4; i++) {
                int slot = old[i];
                if (slot != 0 && EXTEfx.alIsAuxiliaryEffectSlot(slot)) {
                    EXTEfx.alAuxiliaryEffectSloti(slot, EXTEfx.AL_EFFECTSLOT_EFFECT, 0);
                    EXTEfx.alDeleteAuxiliaryEffectSlots(slot);
                }
            }
            for (int i = 5; i <= 8; i++) {
                int eff = old[i];
                if (eff != 0 && EXTEfx.alIsEffect(eff)) {
                    EXTEfx.alDeleteEffects(eff);
                }
            }
            for (int i = 9; i <= 13; i++) {
                int flt = old[i];
                if (flt != 0 && EXTEfx.alIsFilter(flt)) {
                    EXTEfx.alDeleteFilters(flt);
                }
            }
        } catch (Throwable ignored) {}
    }

    private static void oalgo$cleanupExistingEfx(long ctx) {
        if (ctx == 0L) return;
        int[] prev = (int[]) oalgo$efxByCtx.remove(Long.valueOf(ctx));
        if (oalgo$primaryCtx == ctx) {
            oalgo$primaryCtx = 0L;
            oalgo$primaryEfx = null;
        }
        if (prev != null) {
            oalgo$deleteEfxHandles(prev);
        }
    }

    public static void oalgo$onContextDestroyed(long ctx) {
        if (ctx == 0L) return;
        int[] old = (int[]) oalgo$efxByCtx.remove(Long.valueOf(ctx));
        if (oalgo$primaryCtx == ctx) {
            oalgo$primaryCtx = 0L;
            oalgo$primaryEfx = null;
        }
        if (old != null && ALC10.alcGetCurrentContext() == ctx) {
            oalgo$deleteEfxHandles(old);
        }
    }

    private static void oalgo$putEfx(long ctx, int[] arr) {
        if (ctx == 0L || arr == null) return;
        oalgo$efxByCtx.put(Long.valueOf(ctx), arr);
        long p = oalgo$primaryCtx;
        if (p == 0L || p == ctx) {
            oalgo$primaryCtx = ctx;
            oalgo$primaryEfx = arr;
        }
    }
}
""",
    "com/sonicether/soundphysics/mixin/LibraryMixin.java": r"""
package com.sonicether.soundphysics.mixin;
import com.sonicether.soundphysics.SoundPhysics;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
public class LibraryMixin {
    @Shadow
    private long context;

    @Inject(method = {"cleanup"}, at = {@At("HEAD")})
    private void oalgo$onLibraryCleanup(CallbackInfo ci) {
        SoundPhysics.oalgo$onContextDestroyed(this.context);
    }
}
""",
}

# Standalone helper classes compiled cleanly and shipped into target JARs.
HELPER_SOURCES: dict[str, str] = {
    "me/decce/gnetum/platform/neoforge/OalgoWeakReference2ObjectMap.java": r"""
package me.decce.gnetum.platform.neoforge;

import it.unimi.dsi.fastutil.objects.AbstractReference2ObjectMap;
import it.unimi.dsi.fastutil.objects.ObjectOpenHashSet;
import it.unimi.dsi.fastutil.objects.ObjectSet;
import it.unimi.dsi.fastutil.objects.Reference2ObjectMap;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

public final class OalgoWeakReference2ObjectMap<K, V> extends AbstractReference2ObjectMap<K, V> {
    private static final long serialVersionUID = 1L;
    private final HashMap<Object, V> map = new HashMap<>();
    private final ReferenceQueue<Object> queue = new ReferenceQueue<>();
    private final Probe probe = new Probe();

    private static final class WeakKey extends WeakReference<Object> {
        final int hash;

        WeakKey(Object referent, ReferenceQueue<Object> q) {
            super(referent, q);
            this.hash = System.identityHashCode(referent);
        }

        @Override
        public int hashCode() {
            return this.hash;
        }

        @Override
        public boolean equals(Object obj) {
            if (this == obj) return true;
            if (obj instanceof Probe p) {
                Object r = this.get();
                return r != null && r == p.target;
            }
            if (obj instanceof WeakKey other) {
                Object r = this.get();
                return r != null && r == other.get();
            }
            return false;
        }
    }

    private static final class Probe {
        Object target;
        int hash;

        void set(Object t) {
            this.target = t;
            this.hash = System.identityHashCode(t);
        }

        void reset() {
            this.target = null;
        }

        @Override
        public int hashCode() {
            return this.hash;
        }

        @Override
        public boolean equals(Object obj) {
            if (obj instanceof WeakKey wk) {
                Object r = wk.get();
                return r != null && r == this.target;
            }
            return this == obj;
        }
    }

    private void expunge() {
        Reference<?> ref;
        while ((ref = this.queue.poll()) != null) {
            this.map.remove(ref);
        }
    }

    @Override
    public synchronized int size() {
        expunge();
        return this.map.size();
    }

    @Override
    public synchronized boolean containsKey(Object k) {
        if (k == null) return false;
        expunge();
        this.probe.set(k);
        try {
            return this.map.containsKey(this.probe);
        } finally {
            this.probe.reset();
        }
    }

    @Override
    public synchronized V get(Object k) {
        if (k == null) return this.defaultReturnValue();
        expunge();
        this.probe.set(k);
        try {
            V v = this.map.get(this.probe);
            if (v != null || this.map.containsKey(this.probe)) {
                return v;
            }
            return this.defaultReturnValue();
        } finally {
            this.probe.reset();
        }
    }

    @Override
    public synchronized V put(K k, V v) {
        if (k == null) return this.defaultReturnValue();
        expunge();
        WeakKey wk = new WeakKey(k, this.queue);
        V prev = this.map.put(wk, v);
        return prev != null ? prev : this.defaultReturnValue();
    }

    @Override
    public synchronized V remove(Object k) {
        if (k == null) return this.defaultReturnValue();
        expunge();
        this.probe.set(k);
        try {
            V prev = this.map.remove(this.probe);
            return prev != null ? prev : this.defaultReturnValue();
        } finally {
            this.probe.reset();
        }
    }

    @Override
    public synchronized void clear() {
        this.map.clear();
        while (this.queue.poll() != null) {}
    }

    @SuppressWarnings("unchecked")
    synchronized List<K> oalgo$liveKeys() {
        expunge();
        List<K> out = new ArrayList<>(this.map.size());
        for (Object keyObj : this.map.keySet()) {
            if (keyObj instanceof WeakKey wk) {
                Object r = wk.get();
                if (r != null) {
                    out.add((K) r);
                }
            }
        }
        return out;
    }

    @Override
    @SuppressWarnings("unchecked")
    public synchronized ObjectSet<Reference2ObjectMap.Entry<K, V>> reference2ObjectEntrySet() {
        expunge();
        ObjectOpenHashSet<Reference2ObjectMap.Entry<K, V>> out = new ObjectOpenHashSet<>(this.map.size());
        for (Map.Entry<Object, V> e : this.map.entrySet()) {
            if (e.getKey() instanceof WeakKey wk) {
                Object r = wk.get();
                if (r != null) {
                    out.add(new AbstractReference2ObjectMap.BasicEntry<>((K) r, e.getValue()));
                }
            }
        }
        return out;
    }
}
""",
    "me/decce/gnetum/platform/neoforge/OalgoWeakReferenceSet.java": r"""
package me.decce.gnetum.platform.neoforge;

import it.unimi.dsi.fastutil.objects.AbstractReferenceSet;
import it.unimi.dsi.fastutil.objects.ObjectIterator;
import it.unimi.dsi.fastutil.objects.ObjectIterators;

public final class OalgoWeakReferenceSet<K> extends AbstractReferenceSet<K> {
    private final OalgoWeakReference2ObjectMap<K, Boolean> backing = new OalgoWeakReference2ObjectMap<>();

    @Override
    public int size() {
        return this.backing.size();
    }

    @Override
    public boolean contains(Object k) {
        return this.backing.containsKey(k);
    }

    @Override
    public boolean add(K k) {
        if (k == null) return false;
        return this.backing.put(k, Boolean.TRUE) == null;
    }

    @Override
    public boolean remove(Object k) {
        return this.backing.remove(k) != null;
    }

    @Override
    public void clear() {
        this.backing.clear();
    }

    @Override
    public ObjectIterator<K> iterator() {
        return ObjectIterators.asObjectIterator(this.backing.oalgo$liveKeys().iterator());
    }
}
""",
    "de/keksuccino/fancymenu/util/OalgoBoundedLruMap.java": r"""
package de.keksuccino.fancymenu.util;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

public final class OalgoBoundedLruMap<K, V> extends LinkedHashMap<K, V> {
    private static final long serialVersionUID = 1L;
    private final int maxEntries;

    private OalgoBoundedLruMap(int maxEntries) {
        super(Math.min(maxEntries, 64), 0.75f, true);
        this.maxEntries = Math.max(1, maxEntries);
    }

    @Override
    protected boolean removeEldestEntry(Map.Entry<K, V> eldest) {
        return size() > this.maxEntries;
    }

    public static <K, V> Map<K, V> create(int maxEntries) {
        return Collections.synchronizedMap(new OalgoBoundedLruMap<>(maxEntries));
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchW07RetentionThreads {
    private static final String MARKER = "oalgo$w07RetV1";
    private static final int MAX_CLASS_MAJOR = 69;
    private static Path stubDir;

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static ClassNode readStub(String internalName) throws Exception {
        byte[] raw = Files.readAllBytes(stubDir.resolve(internalName + ".class"));
        return readClass(raw);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc != null ? desc : ""));
        }
        return m;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    private static void transplantField(ClassNode target, ClassNode stub, String fieldName) {
        if (hasField(target, fieldName)) return;
        FieldNode f = findField(stub, fieldName);
        if (f == null) throw new IllegalStateException("Missing stub field " + stub.name + "." + fieldName);
        target.fields.add(f);
    }

    private static void transplantOalgoMembers(ClassNode target, ClassNode stub, boolean includeLambdas) {
        Set<String> existingFields = new HashSet<>();
        for (FieldNode f : target.fields) existingFields.add(f.name);
        for (FieldNode f : stub.fields) {
            if (f.name.startsWith("oalgo$") && existingFields.add(f.name)) {
                target.fields.add(f);
            }
        }
        Set<String> existingMethods = new HashSet<>();
        for (MethodNode m : target.methods) existingMethods.add(m.name + m.desc);
        for (MethodNode m : stub.methods) {
            boolean want = m.name.startsWith("oalgo$") || (includeLambdas && m.name.startsWith("lambda$oalgo$"));
            if (want && existingMethods.add(m.name + m.desc)) {
                target.methods.add(m);
            }
        }
    }

    private static void replaceMethod(ClassNode target, MethodNode replacement) {
        for (int i = 0; i < target.methods.size(); i++) {
            MethodNode m = target.methods.get(i);
            if (m.name.equals(replacement.name) && m.desc.equals(replacement.desc)) {
                target.methods.set(i, replacement);
                return;
            }
        }
        target.methods.add(replacement);
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    private static void insertBeforeReturns(MethodNode mn, InsnListProducer producer) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        if (rets.isEmpty()) throw new IllegalStateException("No RETURN in " + mn.name + mn.desc);
        for (AbstractInsnNode ret : rets) {
            mn.instructions.insertBefore(ret, producer.build());
        }
    }

    @FunctionalInterface
    interface InsnListProducer {
        InsnList build();
    }

    private static byte[] writeAndVerify(ClassNode cn, byte[] originalRaw) throws Exception {
        ClassReader origCr = new ClassReader(originalRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(cn.name, out);
        return out;
    }

    private static void verifyClassBytes(String label, byte[] raw) throws Exception {
        int major = ((raw[6] & 0xFF) << 8) | (raw[7] & 0xFF);
        if (major > MAX_CLASS_MAJOR) {
            throw new IllegalStateException("Class " + label + " major=" + major + " > " + MAX_CLASS_MAJOR);
        }
        ClassReader cr = new ClassReader(raw);
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), 0);
        // Check duplicate fields/methods
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : checked.fields) {
            if (!fseen.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : checked.methods) {
            if (!mseen.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(checked.name, m);
        }
    }

    private static void ensureStaticFieldInit(ClassNode cn, String fieldName, String fieldDesc, InsnList initInsns) {
        MethodNode cl = ensureClinit(cn);
        insertBeforeReturns(cl, () -> {
            InsnList list = new InsnList();
            // Clone via simple rebuild is unnecessary if we just build once per return; assume single return in <clinit>
            return list;
        });
    }

    private static void appendToClinit(ClassNode cn, InsnListProducer producer) {
        MethodNode cl = ensureClinit(cn);
        insertBeforeReturns(cl, producer);
    }

    // =========================================================================
    // 1. Gnetum: EventListenerHelper (L-09)
    // =========================================================================
    private static byte[] patchGnetumEventListenerHelper(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        boolean foundSet = false;
        boolean foundMap = false;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                if ("it/unimi/dsi/fastutil/objects/ReferenceOpenHashSet".equals(ti.desc)) foundSet = true;
                if ("it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap".equals(ti.desc)) foundMap = true;
            }
        }
        if (!foundSet || !foundMap) {
            throw new IllegalStateException("Expected ReferenceOpenHashSet and Reference2ObjectOpenHashMap in EventListenerHelper.<clinit>");
        }
        if (check) return new byte[0];

        String weakSet = "me/decce/gnetum/platform/neoforge/OalgoWeakReferenceSet";
        String weakMap = "me/decce/gnetum/platform/neoforge/OalgoWeakReference2ObjectMap";
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                if ("it/unimi/dsi/fastutil/objects/ReferenceOpenHashSet".equals(ti.desc)) {
                    ti.desc = weakSet;
                } else if ("it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap".equals(ti.desc)) {
                    ti.desc = weakMap;
                }
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "<init>".equals(mi.name)) {
                if ("it/unimi/dsi/fastutil/objects/ReferenceOpenHashSet".equals(mi.owner) && "(I)V".equals(mi.desc)) {
                    AbstractInsnNode prev = mi.getPrevious();
                    if (prev != null && (prev.getOpcode() == Opcodes.ICONST_0 || prev.getOpcode() == Opcodes.BIPUSH)) {
                        toRemove.add(prev);
                    } else {
                        throw new IllegalStateException("Expected int arg before ReferenceOpenHashSet.<init>(I)V");
                    }
                    mi.owner = weakSet;
                    mi.desc = "()V";
                } else if ("it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap".equals(mi.owner) && "()V".equals(mi.desc)) {
                    mi.owner = weakMap;
                }
            }
        }
        for (AbstractInsnNode r : toRemove) cl.instructions.remove(r);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 2. Immersive-Suite: InterfaceEventsEntityRendering (L-01)
    // =========================================================================
    private static byte[] patchImmersiveCameraPlayer(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "onIVCameraSetup", "(Lnet/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles;)V");
        AbstractInsnNode afterWrapper = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "mcinterface261/WrapperPlayer".equals(mi.owner)
                    && "getWrapperFor".equals(mi.name)) {
                AbstractInsnNode next = n.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    afterWrapper = next;
                    break;
                }
            }
        }
        if (afterWrapper == null) {
            throw new IllegalStateException("Could not find WrapperPlayer.getWrapperFor + astore in onIVCameraSetup");
        }
        if (check) return new byte[0];

        InsnList clear1 = new InsnList();
        clear1.add(new InsnNode(Opcodes.ACONST_NULL));
        clear1.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "mcPlayer", "Lnet/minecraft/world/entity/player/Player;"));
        mn.instructions.insert(afterWrapper, clear1);

        insertBeforeReturns(mn, () -> {
            InsnList clr = new InsnList();
            clr.add(new InsnNode(Opcodes.ACONST_NULL));
            clr.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "mcPlayer", "Lnet/minecraft/world/entity/player/Player;"));
            return clr;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 3. SuperMartijn642-Suite: EntangledBlockItemModel$1 (L-03)
    // =========================================================================
    private static byte[] patchEntangledBlockItemModel(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        String submitDesc = "(Lnet/minecraft/nbt/CompoundTag;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;IIZI)V";
        MethodNode origSubmit = reqMethod(cn, "submit", submitDesc);
        if (check) return new byte[0];

        origSubmit.name = "oalgo$submitOrig";
        origSubmit.access = Opcodes.ACC_PRIVATE;

        ClassNode stub = readStub("com/supermartijn642/entangled/EntangledBlockItemModel_1_Stub");
        MethodNode wrapper = reqMethod(stub, "submit", submitDesc);
        // Remap owner from EntangledBlockItemModel_1_Stub -> EntangledBlockItemModel$1
        String stubOwner = "com/supermartijn642/entangled/EntangledBlockItemModel_1_Stub";
        String realOwner = "com/supermartijn642/entangled/EntangledBlockItemModel$1";
        for (AbstractInsnNode n = wrapper.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && stubOwner.equals(fi.owner)) {
                fi.owner = realOwner;
            } else if (n instanceof MethodInsnNode mi && stubOwner.equals(mi.owner)) {
                mi.owner = realOwner;
            }
        }
        if (wrapper.localVariables != null) {
            wrapper.localVariables.clear();
        }
        cn.methods.add(wrapper);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 4. Draconic-Suite: GuiEntityRenderer & MobSoul$Client (L-04)
    // =========================================================================
    private static byte[] patchGuiEntityRenderer(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode setEnt = reqMethod(cn, "setEntity", "(Lnet/minecraft/resources/Identifier;)Lcodechicken/lib/gui/modular/elements/GuiEntityRenderer;");
        if (check) return new byte[0];

        ClassNode stub = readStub("codechicken/lib/gui/modular/elements/GuiEntityRenderer");
        transplantOalgoMembers(cn, stub, true);

        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$syncCacheFromMc", "()V", false));
        setEnt.instructions.insert(head);

        appendToClinit(cn, () -> {
            InsnList reg = new InsnList();
            reg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$registerUnloadHook", "()V", false));
            return reg;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchMobSoulClient(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "getRenderEntity", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/world/entity/Entity;");
        AbstractInsnNode getMap = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "com/brandon3055/draconicevolution/items/MobSoul".equals(fi.owner)
                    && "renderEntityMap".equals(fi.name)) {
                getMap = fi;
                break;
            }
        }
        if (getMap == null) {
            throw new IllegalStateException("Could not find GETSTATIC MobSoul.renderEntityMap in MobSoul$Client.getRenderEntity");
        }
        if (check) return new byte[0];

        ClassNode stub = readStub("com/brandon3055/draconicevolution/items/MobSoul$Client");
        transplantOalgoMembers(cn, stub, true);

        // Local 2 is ClientLevel level (verified non-null right before getMap at bci 121)
        InsnList sync = new InsnList();
        sync.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sync.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncCacheLevel", "(Lnet/minecraft/world/level/Level;)V", false));
        mn.instructions.insertBefore(getMap, sync);

        appendToClinit(cn, () -> {
            InsnList reg = new InsnList();
            reg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$registerUnloadHook", "()V", false));
            return reg;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 5. Celestech: RelojCamara, EfectosCohete, CelesTechClient, OalgoSkyPerf,
    //               DibujoCielo$Sprites, CampoEstelar (L-08, C3)
    // =========================================================================
    private static byte[] patchRelojCamara(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "ticksMundo", "()D");
        AbstractInsnNode ifNonNull = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFNONNULL) {
                ifNonNull = n;
                break;
            }
        }
        if (ifNonNull == null) throw new IllegalStateException("Could not find IFNONNULL in RelojCamara.ticksMundo");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/crist/celestech/cliente/supernova/RelojCamara");
        transplantOalgoMembers(cn, stub, false);

        InsnList clr = new InsnList();
        clr.add(new InsnNode(Opcodes.ACONST_NULL));
        clr.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "nivel", "Lnet/minecraft/world/level/Level;"));
        mn.instructions.insert(ifNonNull, clr);

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchEfectosCohete(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode tick = reqMethod(cn, "tick", "(Lcom/crist/celestech/plataforma/PlataformaBE;)V");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/crist/celestech/cliente/plataforma/EfectosCohete");
        transplantOalgoMembers(cn, stub, true);

        appendToClinit(cn, () -> {
            InsnList reg = new InsnList();
            reg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$registerUnloadHook", "()V", false));
            return reg;
        });

        // Guard: if mc.player == null (or mc.level == null) inside tick -> already returns early,
        // and oalgo$onLevelUnload + CelesTechClient.alSalir clear nivelVisto/ESTADOS/ACTIVAS immediately.
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchCelesTechClient(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode alSalir = reqMethod(cn, "alSalir", "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        if (check) return new byte[0];

        insertBeforeReturns(alSalir, () -> {
            InsnList clr = new InsnList();
            clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/crist/celestech/cliente/supernova/RelojCamara", "oalgo$clearLevel", "()V", false));
            clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/crist/celestech/cliente/plataforma/EfectosCohete", "oalgo$clearLevel", "()V", false));
            return clr;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchOalgoSkyPerf(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        String origDesc = "(Lcom/crist/celestech/cliente/cielo/OalgoSkyPerf$Capa;Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;JLcom/crist/celestech/cliente/cielo/TexturasCielo$Clave;Lnet/minecraft/world/phys/Vec3;FFFFFIFFZ)V";
        MethodNode ponerFlat = reqMethod(cn, "ponerFlat", origDesc);
        if (check) return new byte[0];

        // Clone ponerFlat into oalgo$ponerFlatXYZ with trailing (FFF) for wx(slot 15), wy(slot 16), wz(slot 17)
        String xyzDesc = "(Lcom/crist/celestech/cliente/cielo/OalgoSkyPerf$Capa;Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;JLcom/crist/celestech/cliente/cielo/TexturasCielo$Clave;Lnet/minecraft/world/phys/Vec3;FFFFFIFFZFFF)V";
        MethodNode clone = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$ponerFlatXYZ", xyzDesc, null, null);
        ponerFlat.accept(clone);
        clone.name = "oalgo$ponerFlatXYZ";
        clone.desc = xyzDesc;

        // Replace:
        //   aload 5; getfield Vec3.x; d2f; fstore 15
        //   aload 5; getfield Vec3.y; d2f; fstore 16
        //   aload 5; getfield Vec3.z; d2f; fstore 17
        // (remove all 12 instructions because slots 15, 16, 17 are already parameters!)
        // and replace:
        //   aload 5; getfield Vec3.y
        // with:
        //   fload 16; f2d
        int removedLoads = 0;
        int replacedAbsY = 0;
        AbstractInsnNode n = clone.instructions.getFirst();
        while (n != null) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5
                    && next instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && "net/minecraft/world/phys/Vec3".equals(fi.owner)) {
                AbstractInsnNode n2 = next.getNext();
                AbstractInsnNode n3 = (n2 != null) ? n2.getNext() : null;
                if (n2 != null && n2.getOpcode() == Opcodes.D2F
                        && n3 instanceof VarInsnNode st && st.getOpcode() == Opcodes.FSTORE
                        && (st.var == 15 || st.var == 16 || st.var == 17)) {
                    AbstractInsnNode after = n3.getNext();
                    clone.instructions.remove(n);
                    clone.instructions.remove(next);
                    clone.instructions.remove(n2);
                    clone.instructions.remove(n3);
                    removedLoads++;
                    n = after;
                    continue;
                } else if ("y".equals(fi.name)) {
                    AbstractInsnNode after = next.getNext();
                    clone.instructions.insertBefore(n, new VarInsnNode(Opcodes.FLOAD, 16));
                    clone.instructions.insertBefore(n, new InsnNode(Opcodes.F2D));
                    clone.instructions.remove(n);
                    clone.instructions.remove(next);
                    replacedAbsY++;
                    n = after;
                    continue;
                }
            }
            n = next;
        }
        if (removedLoads != 3 || replacedAbsY != 1) {
            throw new IllegalStateException("Unexpected Vec3 pattern in OalgoSkyPerf.ponerFlat: removedLoads=" + removedLoads + " replacedAbsY=" + replacedAbsY);
        }
        if (clone.localVariables != null) clone.localVariables.clear();
        cn.methods.add(clone);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchDibujoCieloSprites(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        ClassNode stub = readStub("com/crist/celestech/cliente/cielo/DibujoCielo$Sprites");
        transplantOalgoMembers(cn, stub, false);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchCampoEstelar(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode pintar = reqMethod(cn, "pintar",
            "(Lcom/crist/celestech/cliente/cielo/DibujoCielo$Sprites;Lcom/crist/celestech/cliente/cielo/CatalogoEstelar;IFFFFFFDFLnet/minecraft/world/phys/Vec3;)V");
        String origEstDesc = "(Lcom/crist/celestech/cliente/cielo/DibujoCielo$Sprites;Lnet/minecraft/world/phys/Vec3;FFFFFIBFFF)V";
        String xyzEstDesc = "(Lcom/crist/celestech/cliente/cielo/DibujoCielo$Sprites;Lnet/minecraft/world/phys/Vec3;FFFFFIBFFFFFF)V";

        // Locate `new Vec3; dup; fload 3; f2d; fload 4; f2d; fload 5; f2d; invokespecial Vec3.<init>(DDD)V; astore 35`
        AbstractInsnNode newVec3 = null;
        AbstractInsnNode astore35 = null;
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = pintar.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/phys/Vec3".equals(ti.desc)) {
                newVec3 = ti;
                AbstractInsnNode cur = ti.getNext();
                while (cur != null) {
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 35) {
                        astore35 = cur;
                        break;
                    }
                    cur = cur.getNext();
                }
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner)
                    && "pintarEstrella".equals(mi.name)
                    && origEstDesc.equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (newVec3 == null || astore35 == null || calls.size() != 2) {
            throw new IllegalStateException("Unexpected CampoEstelar.pintar structure: newVec3=" + (newVec3 != null) + " astore35=" + (astore35 != null) + " calls=" + calls.size());
        }
        if (check) return new byte[0];

        ClassNode stub = readStub("com/crist/celestech/cliente/cielo/CampoEstelar");
        transplantOalgoMembers(cn, stub, false);

        // Replace `new Vec3 ... invokespecial <init>(DDD)V` before `astore 35` with `aconst_null`
        pintar.instructions.insertBefore(newVec3, new InsnNode(Opcodes.ACONST_NULL));
        AbstractInsnNode cur = newVec3;
        while (cur != null && cur != astore35) {
            AbstractInsnNode nxt = cur.getNext();
            pintar.instructions.remove(cur);
            cur = nxt;
        }

        // Redirect both pintarEstrella calls to oalgo$pintarEstrellaXYZ appending fload 3, fload 4, fload 5
        for (MethodInsnNode call : calls) {
            InsnList coords = new InsnList();
            coords.add(new VarInsnNode(Opcodes.FLOAD, 3));
            coords.add(new VarInsnNode(Opcodes.FLOAD, 4));
            coords.add(new VarInsnNode(Opcodes.FLOAD, 5));
            pintar.instructions.insertBefore(call, coords);
            call.name = "oalgo$pintarEstrellaXYZ";
            call.desc = xyzEstDesc;
        }

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 6. FancyMenu: CustomizationOverlay + 5 cache classes (L-11, L-30)
    // =========================================================================
    private static byte[] patchFancyMenuOverlay(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode refresh = reqMethod(cn, "refreshMenuBar", "()V");
        MethodNode keep = reqMethod(cn, "shouldKeepMenuBar", "(Lnet/minecraft/client/gui/screens/Screen;)Z");

        FieldInsnNode putTarget = null;
        for (AbstractInsnNode n = refresh.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && "overlayMenuBarScreen".equals(fi.name)) {
                putTarget = fi;
                break;
            }
        }
        FieldInsnNode getTarget = null;
        for (AbstractInsnNode n = keep.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && cn.name.equals(fi.owner) && "overlayMenuBarScreen".equals(fi.name)) {
                getTarget = fi;
                break;
            }
        }
        if (putTarget == null || getTarget == null) {
            throw new IllegalStateException("Could not find overlayMenuBarScreen PUTSTATIC/GETSTATIC in CustomizationOverlay");
        }
        if (check) return new byte[0];

        ClassNode stub = readStub("de/keksuccino/fancymenu/customization/overlay/CustomizationOverlay");
        transplantOalgoMembers(cn, stub, false);

        refresh.instructions.set(putTarget, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$setOverlayMenuBarScreen",
            "(Lnet/minecraft/client/gui/screens/Screen;)V", false));
        keep.instructions.set(getTarget, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$getOverlayMenuBarScreen",
            "()Lnet/minecraft/client/gui/screens/Screen;", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchFancyMenuBoundedMaps(byte[] raw, boolean check, Set<String> fieldNames) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        int matched = 0;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && fieldNames.contains(fi.name)) {
                matched++;
            }
        }
        if (matched != fieldNames.size()) {
            throw new IllegalStateException("Expected " + fieldNames.size() + " map PUTSTATICs in " + cn.name + ", found " + matched);
        }
        if (check) return new byte[0];

        String lruOwner = "de/keksuccino/fancymenu/util/OalgoBoundedLruMap";
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && fieldNames.contains(fi.name)) {
                // Walk backwards past `Collections.synchronizedMap` (optional) and `new <Map>; dup; invokespecial <init>()`
                AbstractInsnNode cur = fi.getPrevious();
                List<AbstractInsnNode> seq = new ArrayList<>();
                if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/util/Collections".equals(mi.owner) && "synchronizedMap".equals(mi.name)) {
                    seq.add(cur);
                    cur = cur.getPrevious();
                }
                if (cur instanceof MethodInsnNode init && init.getOpcode() == Opcodes.INVOKESPECIAL && "<init>".equals(init.name)) {
                    AbstractInsnNode dup = init.getPrevious();
                    AbstractInsnNode nw = (dup != null) ? dup.getPrevious() : null;
                    if (dup != null && dup.getOpcode() == Opcodes.DUP && nw instanceof TypeInsnNode && nw.getOpcode() == Opcodes.NEW) {
                        seq.add(init);
                        seq.add(dup);
                        seq.add(nw);
                    } else {
                        throw new IllegalStateException("Unexpected map construction pattern before " + cn.name + "." + fi.name);
                    }
                } else {
                    throw new IllegalStateException("Expected map <init> before " + cn.name + "." + fi.name);
                }
                InsnList rep = new InsnList();
                rep.add(new IntInsnNode(Opcodes.SIPUSH, 512));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lruOwner, "create", "(I)Ljava/util/Map;", false));
                cl.instructions.insertBefore(fi, rep);
                for (AbstractInsnNode rm : seq) cl.instructions.remove(rm);
            }
        }
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 7. Firearms-Suite: JEGN + NTGL (L-05, L-25, L-27)
    // =========================================================================
    private static byte[] patchJegGunAttackGoal(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        FieldInsnNode putField = null;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && "SHARED_ROUTE_CACHE".equals(fi.name)) {
                putField = fi;
                break;
            }
        }
        if (putField == null) throw new IllegalStateException("Missing SHARED_ROUTE_CACHE PUTSTATIC in GunAttackGoal");
        if (check) return new byte[0];

        ClassNode stub = readStub("ttv/migami/jeg/entity/ai/GunAttackGoal");
        transplantOalgoMembers(cn, stub, false);

        // Replace `new HashMap; dup; invokespecial <init>()` right before putField with `invokestatic oalgo$newSharedRouteCache()Ljava/util/Map;`
        AbstractInsnNode init = putField.getPrevious();
        AbstractInsnNode dup = (init != null) ? init.getPrevious() : null;
        AbstractInsnNode nw = (dup != null) ? dup.getPrevious() : null;
        if (!(init instanceof MethodInsnNode && init.getOpcode() == Opcodes.INVOKESPECIAL
                && dup != null && dup.getOpcode() == Opcodes.DUP
                && nw instanceof TypeInsnNode && nw.getOpcode() == Opcodes.NEW)) {
            throw new IllegalStateException("Unexpected SHARED_ROUTE_CACHE init in GunAttackGoal.<clinit>");
        }
        cl.instructions.insertBefore(putField, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$newSharedRouteCache", "()Ljava/util/Map;", false));
        cl.instructions.remove(init);
        cl.instructions.remove(dup);
        cl.instructions.remove(nw);

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchJegPatrolManager(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        ClassNode stub = readStub("ttv/migami/jeg/faction/patrol/PatrolEncounterManager");
        transplantOalgoMembers(cn, stub, false);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchJegRaidManager(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        ClassNode stub = readStub("ttv/migami/jeg/faction/raid/FactionRaidManager");
        transplantOalgoMembers(cn, stub, false);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchJegFactionEventTicker(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        ClassNode stub = readStub("ttv/migami/jeg/event/FactionEventTicker");
        transplantOalgoMembers(cn, stub, false);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static void replaceHashMapWithConcurrentHashMap(MethodNode cl, String owner, String fieldName) {
        FieldInsnNode putField = null;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && owner.equals(fi.owner) && fieldName.equals(fi.name)) {
                putField = fi;
                break;
            }
        }
        if (putField == null) throw new IllegalStateException("Missing PUTSTATIC " + owner + "." + fieldName);
        AbstractInsnNode init = putField.getPrevious();
        AbstractInsnNode dup = (init != null) ? init.getPrevious() : null;
        AbstractInsnNode nw = (dup != null) ? dup.getPrevious() : null;
        if (init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && "java/util/HashMap".equals(mi.owner) && "()V".equals(mi.desc)
                && dup != null && dup.getOpcode() == Opcodes.DUP
                && nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
            ti.desc = "java/util/concurrent/ConcurrentHashMap";
            mi.owner = "java/util/concurrent/ConcurrentHashMap";
        } else {
            throw new IllegalStateException("Expected new HashMap() before " + owner + "." + fieldName);
        }
    }

    private static byte[] patchNtglClientMeleeHandler(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode onTick = reqMethod(cn, "onClientTick", "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Pre;)V");
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/nukateam/ntgl/client/util/handler/ClientMeleeHandler");
        transplantOalgoMembers(cn, stub, false);
        replaceHashMapWithConcurrentHashMap(cl, cn.name, "TRACKER_MAP");

        onTick.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pruneStaleTrackers", "()V", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchNtglEntityReloadTracker(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode onTick = reqMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Pre;)V");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/nukateam/ntgl/common/util/trackers/EntityReloadTracker");
        transplantOalgoMembers(cn, stub, false);

        onTick.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pruneRemoved", "()V", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchNtglEntityEvents(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode onDeath = reqMethod(cn, "onLivingDeathEvent", "(Lnet/neoforged/neoforge/event/entity/living/LivingDeathEvent;)V");
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/nukateam/ntgl/common/handlers/EntityEvents");
        transplantOalgoMembers(cn, stub, false);
        replaceHashMapWithConcurrentHashMap(cl, cn.name, "PLAYER_MODIFIERS");

        insertBeforeReturns(onDeath, () -> {
            InsnList rm = new InsnList();
            rm.add(new VarInsnNode(Opcodes.ALOAD, 1)); // local 1 = LivingEntity entity
            rm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeEntityModifier", "(Lnet/minecraft/world/entity/Entity;)V", false));
            return rm;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 8. Neruina: PersitanceHandler (L-06)
    // =========================================================================
    private static byte[] patchNeruinaPersitanceHandler(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode update = reqMethod(cn, "updateServerState", "(Lnet/minecraft/server/MinecraftServer;)V");
        MethodNode getLv = reqMethod(cn, "getLevel", "()Lnet/minecraft/server/level/ServerLevel;");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/bawnorton/neruina/handler/PersitanceHandler");
        transplantOalgoMembers(cn, stub, false);

        int puts = 0, gets = 0;
        for (MethodNode mn : new MethodNode[]{update, getLv}) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "level".equals(fi.name)) {
                    if (fi.getOpcode() == Opcodes.PUTSTATIC) {
                        mn.instructions.set(fi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$setLevel", "(Lnet/minecraft/server/level/ServerLevel;)V", false));
                        puts++;
                    } else if (fi.getOpcode() == Opcodes.GETSTATIC) {
                        mn.instructions.set(fi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$getLevel", "()Lnet/minecraft/server/level/ServerLevel;", false));
                        gets++;
                    }
                }
                n = next;
            }
        }
        if (puts != 1 || gets < 3) {
            throw new IllegalStateException("Unexpected PersitanceHandler.level refs: puts=" + puts + " gets=" + gets);
        }

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 9. TechPower-Suite: PneumaticCraft GlobalVariableManager (L-07 ONLY!)
    // =========================================================================
    private static byte[] patchPncGlobalVariableManager(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode getOw = reqMethod(cn, "getOverworld", "()Lnet/minecraft/server/level/ServerLevel;");
        if (check) return new byte[0];

        ClassNode stub = readStub("me/desht/pneumaticcraft/common/variables/GlobalVariableManager");
        transplantOalgoMembers(cn, stub, false);

        int puts = 0, gets = 0;
        for (AbstractInsnNode n = getOw.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "overworld".equals(fi.name)) {
                if (fi.getOpcode() == Opcodes.PUTSTATIC) {
                    getOw.instructions.set(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$setOverworld", "(Lnet/minecraft/server/level/ServerLevel;)V", false));
                    puts++;
                } else if (fi.getOpcode() == Opcodes.GETSTATIC) {
                    getOw.instructions.set(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getOverworld", "()Lnet/minecraft/server/level/ServerLevel;", false));
                    gets++;
                }
            }
            n = next;
        }
        if (puts != 1 || gets < 3) {
            throw new IllegalStateException("Unexpected GlobalVariableManager.overworld refs: puts=" + puts + " gets=" + gets);
        }

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchPncGlobalVariableListener(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode onStart = reqMethod(cn, "onServerStarting", "(Lnet/neoforged/neoforge/event/server/ServerAboutToStartEvent;)V");
        if (check) return new byte[0];

        ClassNode stub = readStub("me/desht/pneumaticcraft/common/variables/GlobalVariableManager$Listener");
        transplantOalgoMembers(cn, stub, false);

        insertBeforeReturns(onStart, () -> {
            InsnList clr = new InsnList();
            clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "me/desht/pneumaticcraft/common/variables/GlobalVariableManager", "oalgo$clearOverworld", "()V", false));
            return clr;
        });

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 10. IronsSpellbooks-Suite: GenerateSiteData (L-13 ONLY!)
    // =========================================================================
    private static byte[] patchIronsGenerateSiteData(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "generateRecipeData", "(Lnet/minecraft/commands/CommandSourceStack;)V");
        if (check) return new byte[0];

        List<AbstractInsnNode> exits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN || n.getOpcode() == Opcodes.ATHROW) {
                exits.add(n);
            }
        }
        if (exits.size() < 2) {
            throw new IllegalStateException("Expected RETURN and ATHROW exits in GenerateSiteData.generateRecipeData");
        }
        for (AbstractInsnNode ex : exits) {
            InsnList clr = new InsnList();
            clr.add(new InsnNode(Opcodes.ACONST_NULL));
            clr.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
            mn.instructions.insertBefore(ex, clr);
        }

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 11. TaCZ-Suite: SecondOrderDynamics, FirstPersonRenderGunEvent,
    //                 LocalPlayerDataHolder, TaczRenderTypes, ReloadResourceEvent
    // =========================================================================
    private static byte[] patchTaczSecondOrderDynamics(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        MethodNode upd = reqMethod(cn, "update", "()V");
        FieldNode stopField = findField(cn, "stop");
        if (stopField == null) throw new IllegalStateException("Missing SecondOrderDynamics.stop field");

        LdcInsnNode sleep6 = null;
        for (AbstractInsnNode n = upd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(6L).equals(ldc.cst)) {
                AbstractInsnNode nx = ldc.getNext();
                if (nx instanceof MethodInsnNode mi && "java/lang/Thread".equals(mi.owner) && "sleep".equals(mi.name)) {
                    sleep6 = ldc;
                    break;
                }
            }
        }
        if (sleep6 == null) throw new IllegalStateException("Could not find Thread.sleep(6L) in SecondOrderDynamics.update()");
        if (check) return new byte[0];

        // Make stop volatile for cross-thread visibility
        stopField.access |= Opcodes.ACC_VOLATILE;

        ClassNode stub = readStub("com/tacz/guns/util/math/SecondOrderDynamics");
        transplantOalgoMembers(cn, stub, true);

        // Replace <clinit> with daemon thread pool + oalgo$threadSeq initialization (no 15-thread eager warmup!)
        MethodNode newCl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        newCl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicInteger"));
        newCl.instructions.add(new InsnNode(Opcodes.DUP));
        newCl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        newCl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "(I)V", false));
        newCl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$threadSeq", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        newCl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$createDaemonExecutor", "()Ljava/util/concurrent/ScheduledExecutorService;", false));
        newCl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "executorService", "Ljava/util/concurrent/ScheduledExecutorService;"));
        newCl.instructions.add(new InsnNode(Opcodes.RETURN));
        replaceMethod(cn, newCl);

        // Replace LDC 6L with INVOKESTATIC oalgo$sleepMillis()J
        upd.instructions.set(sleep6, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sleepMillis", "()J", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchTaczFirstPersonRenderGunEvent(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "applyFirstPersonPositioningTransform",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/tacz/guns/client/model/BedrockGunModel;Lnet/minecraft/world/item/ItemStack;FFLcom/tacz/guns/client/resource/pojo/display/gun/AdsPath;)V");
        FieldInsnNode putDyn = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && "SWITCH_VIEW_DYNAMICS".equals(fi.name)) {
                putDyn = fi;
                break;
            }
        }
        if (putDyn == null) throw new IllegalStateException("Missing PUTSTATIC SWITCH_VIEW_DYNAMICS in FirstPersonRenderGunEvent");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/tacz/guns/client/event/FirstPersonRenderGunEvent");
        transplantOalgoMembers(cn, stub, false);

        mn.instructions.set(putDyn, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$setSwitchViewDynamics",
            "(Lcom/tacz/guns/util/math/SecondOrderDynamics;)V", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchTaczLocalPlayerDataHolder(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        MethodInsnNode newPool = null;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/concurrent/Executors".equals(mi.owner)
                    && "newScheduledThreadPool".equals(mi.name)
                    && "(I)Ljava/util/concurrent/ScheduledExecutorService;".equals(mi.desc)) {
                newPool = mi;
                break;
            }
        }
        if (newPool == null) throw new IllegalStateException("Missing Executors.newScheduledThreadPool(I) in LocalPlayerDataHolder.<clinit>");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/tacz/guns/client/gameplay/LocalPlayerDataHolder");
        transplantOalgoMembers(cn, stub, true);

        // Initialize oalgo$threadSeq at HEAD of <clinit> BEFORE newPool runs!
        InsnList seqInit = new InsnList();
        seqInit.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicInteger"));
        seqInit.add(new InsnNode(Opcodes.DUP));
        seqInit.add(new InsnNode(Opcodes.ICONST_1));
        seqInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "(I)V", false));
        seqInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$threadSeq", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        cl.instructions.insert(seqInit);

        cl.instructions.set(newPool, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$newDaemonScheduledPool",
            "(I)Ljava/util/concurrent/ScheduledExecutorService;", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchTaczRenderTypes(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        ClassNode stub = readStub("com/tacz/guns/client/renderer/TaczRenderTypes");
        transplantOalgoMembers(cn, stub, false);
        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchTaczReloadResourceEvent(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "onTextureStitchEventPost", "(Lnet/neoforged/neoforge/client/event/TextureAtlasStitchedEvent;)V");
        AbstractInsnNode clearSnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/tacz/guns/client/sound/SoundPlayManager".equals(mi.owner)
                    && "clearSoundResourceCache".equals(mi.name)) {
                clearSnd = mi;
                break;
            }
        }
        if (clearSnd == null) throw new IllegalStateException("Missing SoundPlayManager.clearSoundResourceCache in ReloadResourceEvent");
        if (check) return new byte[0];

        mn.instructions.insert(clearSnd, new MethodInsnNode(
            Opcodes.INVOKESTATIC, "com/tacz/guns/client/renderer/TaczRenderTypes", "oalgo$clearCaches", "()V", false));

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // 12. VoiceChat-Suite: SoundPhysics & LibraryMixin (L-26)
    // =========================================================================
    private static byte[] patchSoundPhysics(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode setup = reqMethod(cn, "setupEFX", "()V");
        MethodNode putEfx = reqMethod(cn, "oalgo$putEfx", "(J[I)V");
        // Find `bipush 14; newarray int` inside setupEFX (right after EFX extension check)
        AbstractInsnNode allocArr = null;
        for (AbstractInsnNode n = setup.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 14) {
                AbstractInsnNode nx = ii.getNext();
                if (nx instanceof IntInsnNode na && na.getOpcode() == Opcodes.NEWARRAY) {
                    allocArr = ii;
                    break;
                }
            }
        }
        if (allocArr == null) throw new IllegalStateException("Could not find new int[14] in SoundPhysics.setupEFX");
        if (check) return new byte[0];

        ClassNode stub = readStub("com/sonicether/soundphysics/SoundPhysics");
        for (String mname : new String[]{"oalgo$deleteEfxHandles", "oalgo$cleanupExistingEfx", "oalgo$onContextDestroyed"}) {
            MethodNode m = reqMethod(stub, mname, null);
            replaceMethod(cn, m);
        }
        // Upgrade oalgo$putEfx so primaryCtx/primaryEfx refresh when re-initializing same context
        replaceMethod(cn, reqMethod(stub, "oalgo$putEfx", "(J[I)V"));

        // Before allocating new EFX handles in setupEFX(), delete any prior handles for local 0 (ctx)
        InsnList preClean = new InsnList();
        preClean.add(new VarInsnNode(Opcodes.LLOAD, 0));
        preClean.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cleanupExistingEfx", "(J)V", false));
        setup.instructions.insertBefore(allocArr, preClean);

        addMarker(cn);
        return writeAndVerify(cn, raw);
    }

    private static byte[] patchSoundPhysicsLibraryMixin(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        // Do NOT add unannotated marker field to a @Mixin class; check method presence instead!
        if (findMethod(cn, "oalgo$onLibraryCleanup", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V") != null) {
            return null;
        }
        if (check) return new byte[0];

        ClassNode stub = readStub("com/sonicether/soundphysics/mixin/LibraryMixin");
        transplantField(cn, stub, "context");
        MethodNode inj = reqMethod(stub, "oalgo$onLibraryCleanup", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        cn.methods.add(inj);
        return writeAndVerify(cn, raw);
    }

    // =========================================================================
    // Dispatcher
    // =========================================================================
    private static byte[] dispatch(String rel, byte[] raw, boolean check) throws Exception {
        return switch (rel) {
            case "me/decce/gnetum/platform/neoforge/EventListenerHelper.class" -> patchGnetumEventListenerHelper(raw, check);
            case "mcinterface261/InterfaceEventsEntityRendering.class" -> patchImmersiveCameraPlayer(raw, check);
            case "com/supermartijn642/entangled/EntangledBlockItemModel$1.class" -> patchEntangledBlockItemModel(raw, check);
            case "codechicken/lib/gui/modular/elements/GuiEntityRenderer.class" -> patchGuiEntityRenderer(raw, check);
            case "com/brandon3055/draconicevolution/items/MobSoul$Client.class" -> patchMobSoulClient(raw, check);
            case "com/crist/celestech/cliente/supernova/RelojCamara.class" -> patchRelojCamara(raw, check);
            case "com/crist/celestech/cliente/plataforma/EfectosCohete.class" -> patchEfectosCohete(raw, check);
            case "com/crist/celestech/CelesTechClient.class" -> patchCelesTechClient(raw, check);
            case "com/crist/celestech/cliente/cielo/OalgoSkyPerf.class" -> patchOalgoSkyPerf(raw, check);
            case "com/crist/celestech/cliente/cielo/DibujoCielo$Sprites.class" -> patchDibujoCieloSprites(raw, check);
            case "com/crist/celestech/cliente/cielo/CampoEstelar.class" -> patchCampoEstelar(raw, check);
            case "de/keksuccino/fancymenu/customization/overlay/CustomizationOverlay.class" -> patchFancyMenuOverlay(raw, check);
            case "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/Base64DecodePlaceholder.class" ->
                patchFancyMenuBoundedMaps(raw, check, Set.of("DECODE_CACHE"));
            case "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/Base64EncodePlaceholder.class" ->
                patchFancyMenuBoundedMaps(raw, check, Set.of("ENCODE_CACHE"));
            case "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/ServerSideNbtDataGetPlaceholder.class" ->
                patchFancyMenuBoundedMaps(raw, check, Set.of("CACHE", "PENDING_REQUESTS"));
            case "de/keksuccino/fancymenu/customization/placeholder/placeholders/world/GameruleValuePlaceholder.class" ->
                patchFancyMenuBoundedMaps(raw, check, Set.of("CACHE", "PENDING_REQUESTS"));
            case "de/keksuccino/fancymenu/util/minecraftuser/v2/MinecraftUsers.class" ->
                patchFancyMenuBoundedMaps(raw, check, Set.of("CACHED_PROFILES", "CACHED_PROFILE_TEXTURES"));
            case "ttv/migami/jeg/entity/ai/GunAttackGoal.class" -> patchJegGunAttackGoal(raw, check);
            case "ttv/migami/jeg/faction/patrol/PatrolEncounterManager.class" -> patchJegPatrolManager(raw, check);
            case "ttv/migami/jeg/faction/raid/FactionRaidManager.class" -> patchJegRaidManager(raw, check);
            case "ttv/migami/jeg/event/FactionEventTicker.class" -> patchJegFactionEventTicker(raw, check);
            case "com/nukateam/ntgl/client/util/handler/ClientMeleeHandler.class" -> patchNtglClientMeleeHandler(raw, check);
            case "com/nukateam/ntgl/common/util/trackers/EntityReloadTracker.class" -> patchNtglEntityReloadTracker(raw, check);
            case "com/nukateam/ntgl/common/handlers/EntityEvents.class" -> patchNtglEntityEvents(raw, check);
            case "com/bawnorton/neruina/handler/PersitanceHandler.class" -> patchNeruinaPersitanceHandler(raw, check);
            case "me/desht/pneumaticcraft/common/variables/GlobalVariableManager.class" -> patchPncGlobalVariableManager(raw, check);
            case "me/desht/pneumaticcraft/common/variables/GlobalVariableManager$Listener.class" -> patchPncGlobalVariableListener(raw, check);
            case "io/redspace/ironsspellbooks/command/GenerateSiteData.class" -> patchIronsGenerateSiteData(raw, check);
            case "com/tacz/guns/util/math/SecondOrderDynamics.class" -> patchTaczSecondOrderDynamics(raw, check);
            case "com/tacz/guns/client/event/FirstPersonRenderGunEvent.class" -> patchTaczFirstPersonRenderGunEvent(raw, check);
            case "com/tacz/guns/client/gameplay/LocalPlayerDataHolder.class" -> patchTaczLocalPlayerDataHolder(raw, check);
            case "com/tacz/guns/client/renderer/TaczRenderTypes.class" -> patchTaczRenderTypes(raw, check);
            case "com/tacz/guns/client/event/ReloadResourceEvent.class" -> patchTaczReloadResourceEvent(raw, check);
            case "com/sonicether/soundphysics/SoundPhysics.class" -> patchSoundPhysics(raw, check);
            case "com/sonicether/soundphysics/mixin/LibraryMixin.class" -> patchSoundPhysicsLibraryMixin(raw, check);
            default -> throw new IllegalArgumentException("Unknown target class: " + rel);
        };
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: PatchW07RetentionThreads <check|apply> <stubDir> <inDir> <outDir> <relClass>...");
            System.exit(2);
        }
        boolean check = "check".equals(args[0]);
        if (!check && !"apply".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        stubDir = Path.of(args[1]);
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        int pending = 0;
        int patched = 0;
        for (int i = 4; i < args.length; i++) {
            String rel = args[i];
            Path inFile = inDir.resolve(rel);
            if (!Files.isRegularFile(inFile)) {
                throw new IllegalStateException("Missing extracted class: " + rel);
            }
            byte[] raw = Files.readAllBytes(inFile);
            byte[] res = dispatch(rel, raw, check);
            if (res != null) {
                pending++;
                if (!check) {
                    Path outFile = outDir.resolve(rel);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, res);
                    patched++;
                }
            }
        }
        System.out.println("RESULT mode=" + args[0] + " pending=" + pending + " patched=" + patched);
        if (check && pending > 0) {
            System.exit(1);
        }
    }
}
"""

JAR_CLASS_MAP: dict[str, tuple[str, ...]] = {
    "Gnetum-4.8.0+26.4.1-neoforge.jar": (
        "me/decce/gnetum/platform/neoforge/EventListenerHelper.class",
    ),
    "Immersive-Suite-26.4.jar": (
        "mcinterface261/InterfaceEventsEntityRendering.class",
    ),
    "SuperMartijn642-Suite-26.4.jar": (
        "com/supermartijn642/entangled/EntangledBlockItemModel$1.class",
    ),
    "Draconic-Suite-26.4.jar": (
        "codechicken/lib/gui/modular/elements/GuiEntityRenderer.class",
        "com/brandon3055/draconicevolution/items/MobSoul$Client.class",
    ),
    "celestech-26.4.jar": (
        "com/crist/celestech/cliente/supernova/RelojCamara.class",
        "com/crist/celestech/cliente/plataforma/EfectosCohete.class",
        "com/crist/celestech/CelesTechClient.class",
        "com/crist/celestech/cliente/cielo/OalgoSkyPerf.class",
        "com/crist/celestech/cliente/cielo/DibujoCielo$Sprites.class",
        "com/crist/celestech/cliente/cielo/CampoEstelar.class",
    ),
    "FancyMenu-Suite-26.4.jar": (
        "de/keksuccino/fancymenu/customization/overlay/CustomizationOverlay.class",
        "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/Base64DecodePlaceholder.class",
        "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/Base64EncodePlaceholder.class",
        "de/keksuccino/fancymenu/customization/placeholder/placeholders/advanced/ServerSideNbtDataGetPlaceholder.class",
        "de/keksuccino/fancymenu/customization/placeholder/placeholders/world/GameruleValuePlaceholder.class",
        "de/keksuccino/fancymenu/util/minecraftuser/v2/MinecraftUsers.class",
    ),
    "Firearms-Suite-26.4.jar": (
        "ttv/migami/jeg/entity/ai/GunAttackGoal.class",
        "ttv/migami/jeg/faction/patrol/PatrolEncounterManager.class",
        "ttv/migami/jeg/faction/raid/FactionRaidManager.class",
        "ttv/migami/jeg/event/FactionEventTicker.class",
        "com/nukateam/ntgl/client/util/handler/ClientMeleeHandler.class",
        "com/nukateam/ntgl/common/util/trackers/EntityReloadTracker.class",
        "com/nukateam/ntgl/common/handlers/EntityEvents.class",
    ),
    "neruina-3.3.5+26.4-neoforge.jar": (
        "com/bawnorton/neruina/handler/PersitanceHandler.class",
    ),
    "TechPower-Suite-26.4.jar": (
        "me/desht/pneumaticcraft/common/variables/GlobalVariableManager.class",
        "me/desht/pneumaticcraft/common/variables/GlobalVariableManager$Listener.class",
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        "io/redspace/ironsspellbooks/command/GenerateSiteData.class",
    ),
    "TaCZ-Suite-26.4.jar": (
        "com/tacz/guns/util/math/SecondOrderDynamics.class",
        "com/tacz/guns/client/event/FirstPersonRenderGunEvent.class",
        "com/tacz/guns/client/gameplay/LocalPlayerDataHolder.class",
        "com/tacz/guns/client/renderer/TaczRenderTypes.class",
        "com/tacz/guns/client/event/ReloadResourceEvent.class",
    ),
    "VoiceChat-Suite-26.4.jar": (
        "com/sonicether/soundphysics/SoundPhysics.class",
        "com/sonicether/soundphysics/mixin/LibraryMixin.class",
    ),
}

# Helper .class files to add into specific JARs (sorted deterministically)
JAR_EXTRA_CLASSES: dict[str, tuple[str, ...]] = {
    "Gnetum-4.8.0+26.4.1-neoforge.jar": (
        "me/decce/gnetum/platform/neoforge/OalgoWeakReference2ObjectMap.class",
        "me/decce/gnetum/platform/neoforge/OalgoWeakReference2ObjectMap$Probe.class",
        "me/decce/gnetum/platform/neoforge/OalgoWeakReference2ObjectMap$WeakKey.class",
        "me/decce/gnetum/platform/neoforge/OalgoWeakReferenceSet.class",
    ),
    "FancyMenu-Suite-26.4.jar": (
        "de/keksuccino/fancymenu/util/OalgoBoundedLruMap.class",
    ),
}


def compile_toolchain(work_dir: Path, asm_cp: str) -> tuple[str, Path, Path]:
    javac_bin, java_bin = find_java_tools()
    stub_src = work_dir / "stub_src"
    stub_cls = work_dir / "stub_cls"
    helper_src = work_dir / "helper_src"
    helper_cls = work_dir / "helper_cls"
    tool_src = work_dir / "tool_src"
    tool_cls = work_dir / "tool_cls"
    for d in (stub_src, stub_cls, helper_src, helper_cls, tool_src, tool_cls):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Compile stubs
    stub_files: list[str] = []
    for rel, src in sorted(STUB_SOURCES.items()):
        p = stub_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.lstrip("\n"), encoding="utf-8")
        stub_files.append(p.as_posix())

    argfile_stub = work_dir / "stub.args"
    argfile_stub.write_text(
        "\n".join(f'"{f}"' for f in stub_files), encoding="utf-8"
    )
    res = subprocess.run(
        [javac_bin, "--release", "25", "-encoding", "UTF-8", "-d", str(stub_cls), f"@{argfile_stub}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Stub compile failed:\n{res.stdout}\n{res.stderr}")

    # 2. Compile shipped helper classes against stub_cls
    helper_files: list[str] = []
    for rel, src in sorted(HELPER_SOURCES.items()):
        p = helper_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.lstrip("\n"), encoding="utf-8")
        helper_files.append(p.as_posix())

    argfile_helper = work_dir / "helper.args"
    argfile_helper.write_text(
        "\n".join(f'"{f}"' for f in helper_files), encoding="utf-8"
    )
    res = subprocess.run(
        [
            javac_bin, "--release", "25", "-encoding", "UTF-8",
            "-cp", str(stub_cls), "-d", str(helper_cls), f"@{argfile_helper}",
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Helper compile failed:\n{res.stdout}\n{res.stderr}")

    # 3. Compile ASM patcher driver
    patcher_java = tool_src / "PatchW07RetentionThreads.java"
    patcher_java.write_text(PATCHER_JAVA.lstrip("\n"), encoding="utf-8")
    res = subprocess.run(
        [
            javac_bin, "--release", "25", "-encoding", "UTF-8",
            "-cp", asm_cp, "-d", str(tool_cls), str(patcher_java),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Patcher compile failed:\n{res.stdout}\n{res.stderr}")

    return java_bin, stub_cls, helper_cls


def rewrite_jar_with_additions(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    name = zi.filename
                    if is_signature_entry(name):
                        continue
                    if name in written:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    written.add(name)
                    if name in replacements:
                        data = replacements[name]
                    elif name in additions:
                        data = additions[name]
                    else:
                        data = zin.read(name)
                    # Preserve ZIP_STORED for directories and nested JiJ JARs
                    if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED or (
                        name.endswith(".jar") and ("META-INF/jarjar/" in name or "META-INF/jars/" in name)
                    ):
                        out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                        out_zi.compress_type = zipfile.ZIP_STORED
                        out_zi.external_attr = zi.external_attr
                        out_zi.create_system = zi.create_system
                        out_zi.comment = zi.comment
                        write_zip_entry(zout, out_zi, data)
                    else:
                        write_zip_entry(zout, zi, data)
                for name in sorted(additions.keys()):
                    if name in written:
                        continue
                    written.add(name)
                    new_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_zi.compress_type = zipfile.ZIP_DEFLATED
                    new_zi.external_attr = 0o100644 << 16
                    zout.writestr(new_zi, additions[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def process_jar(
    jar_path: Path,
    mode: str,
    java_bin: str,
    tool_cls: Path,
    stub_cls: Path,
    helper_cls: Path,
    asm_cp: str,
    work_dir: Path,
) -> int:
    jar_name = jar_path.name
    classes = JAR_CLASS_MAP.get(jar_name)
    if not classes:
        raise ValueError(f"Unsupported JAR: {jar_name}")
    extras = JAR_EXTRA_CLASSES.get(jar_name, ())

    safe_tag = jar_name.replace(".", "_").replace("+", "_")
    in_dir = work_dir / f"in_{safe_tag}"
    out_dir = work_dir / f"out_{safe_tag}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    missing_extras: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in classes:
            if rel not in names:
                raise RuntimeError(f"Missing target class {rel} in {jar_name}")
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
        for ex in extras:
            if ex not in names:
                missing_extras.append(ex)

    cp = str(tool_cls) + os.pathsep + asm_cp
    cmd = [
        java_bin, "-cp", cp, "PatchW07RetentionThreads",
        mode, str(stub_cls), str(in_dir), str(out_dir), *classes,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode not in (0, 1):
        raise RuntimeError(f"ASM tool failed for {jar_name} (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")

    if mode == "check":
        pending = (res.returncode == 1) or bool(missing_extras)
        status = "UNPATCHED" if pending else "PATCHED"
        print(f"CHECK {status}: {jar_name} ({res.stdout.strip()}, missing_helpers={len(missing_extras)})")
        return 1 if pending else 0

    replacements: dict[str, bytes] = {}
    for rel in classes:
        out_file = out_dir / rel
        if out_file.is_file():
            replacements[rel] = out_file.read_bytes()

    additions: dict[str, bytes] = {}
    for ex in extras:
        if ex in missing_extras or replacements:
            hfile = helper_cls / ex
            if not hfile.is_file():
                raise RuntimeError(f"Compiled helper missing: {hfile}")
            additions[ex] = hfile.read_bytes()

    if not replacements and not missing_extras:
        print(f"SKIP (already patched): {jar_name} sha256={sha256_file(jar_path)[:16]}")
        return 0

    rewrite_jar_with_additions(jar_path, replacements, additions)
    print(
        f"APPLIED: {jar_name} patched_classes={len(replacements)} added_helpers={len(additions)} "
        f"sha256={sha256_file(jar_path)}"
    )
    return 0


def resolve_targets(mods_dir: Path | None, positional: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    candidates: list[Path] = []
    if mods_dir is not None:
        candidates.append(mods_dir)
    candidates.extend(positional)

    for c in candidates:
        if c.is_dir():
            for name in TARGET_JARS:
                jp = c / name
                if jp.is_file():
                    rp = jp.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(jp)
        elif c.is_file():
            if c.name not in JAR_CLASS_MAP:
                raise ValueError(f"Not a target JAR of this patcher: {c.name}")
            rp = c.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(c)
        else:
            raise FileNotFoundError(f"Target path not found: {c}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 7 retention, CampoEstelar Vec3, TaCZ thread pool & SoundPhysics EFX patcher (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if target JARs are patched (0=patched, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JARs")
    parser.add_argument("--mods", type=Path, default=None, help="Directory containing mod JARs")
    parser.add_argument("--asm-dir", type=str, default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    parser.add_argument("targets", nargs="*", type=Path, help="Optional JAR paths or mods directories")
    args = parser.parse_args(argv)

    if args.mods is None and not args.targets:
        parser.error("Provide --mods <dir> or one or more target JAR/directory paths")

    try:
        targets = resolve_targets(args.mods, args.targets)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not targets:
        print("ERROR: No matching target JARs found.", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    action = "check" if args.check else "apply"
    rc = 0
    with tempfile.TemporaryDirectory(prefix="w07_ret_patch_") as td:
        wd = Path(td)
        try:
            java_bin, stub_cls, helper_cls = compile_toolchain(wd, asm_cp)
            tool_cls = wd / "tool_cls"
            for jar in targets:
                res = process_jar(jar, action, java_bin, tool_cls, stub_cls, helper_cls, asm_cp, wd)
                if res != 0:
                    rc = max(rc, res)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
