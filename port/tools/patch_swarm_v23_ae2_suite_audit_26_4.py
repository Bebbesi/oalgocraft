#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 deep audit & optimization patcher for AE2-Suite-26.4.jar
(26 target classes + 4 tiny helper classes).

Summary of fixes:
1.  appeng/me/service/helpers/NetworkCraftingProviders$PatternsForKey:
    - P0 fix: sortPatterns() never cleared needsSorting = false, re-running a 5-stage Stream
      pipeline on every autocrafting lookup forever. Replaced with zero-stream stable sort +
      order-preserving HashSet dedup via OalgoAe2AuditOpt.sortAndDedupe and sets needsSorting = false.
2.  appeng/me/service/CraftingService:
    - onServerEndTick(): guard craftingLinks.values().removeIf(...) with !isEmpty() to stop
      per-tick capturing Predicate lambda allocations on idle ME networks.
3.  appeng/client/gui/widgets/InfoBar:
    - render(): replace per-frame Stream max() with zero-alloc indexed for-loop.
4.  net/pedroksl/advanced_ae/gui/quantumcomputer/InfoBar:
    - render(): replace per-frame Stream max() with zero-alloc indexed for-loop.
5.  gripe/_90/megacells/item/cell/BulkCellInventory:
    - getAvailableStacks(): replace compressedStacks.keySet().stream().takeWhile().forEach()
      with zero-alloc entrySet() loop breaking on storedItem.equals(key).
6.  com/almostreliable/merequester/client/abstraction/AbstractRequesterScreen:
    - slotClicked(): fix right-click container button check (3 -> 1; slotClicked uses 0-based IDs).
7.  com/glodblock/github/extendedae/client/gui/widget/WorldDisplay:
    - mouseDragged(): SDL3 buttons (0 -> 1 rotate, 1 -> 3 pan).
8.  com/extendedae_plus/mixin/ae2/client/gui/AEBaseScreenMixin:
    - eap$craftingCpuShiftLeftClick (0 -> 1), eap$craftingCpuShiftRightClick (1 -> 3).
    - Cache reflective Field lookups in eap$getIntField, eap$getFont, eap$getStyle, and
      eap$maxPageLocal via com/extendedae_plus/util/OalgoFieldCache.
9.  com/extendedae_plus/mixin/extendedae/client/gui/GuiExPatternTerminalMixin:
    - eap$onMouseClicked(): SDL3 left-click (0 -> 1).
10. com/extendedae_plus/server/JeiSyncManager:
    - Delegate onPlayerTick to OalgoJeiSyncOpt (AEKeyFilter.none(), primitive fastutil
      Object2LongOpenHashMap, KeyCounter.get() lookup, reusable seen set cleared in finally)
      and call OalgoJeiSyncOpt.remove(uuid) from onPlayerLogout.
11. com/extendedae_plus/util/wireless/WirelessTeamUtil:
    - Cache FTBTeamsAPI Class/Method handles via OalgoFtbTeamsCache and cast Optional directly.
12. rearth/ae2helpers/mixin/crafter/GhostSlotInteractionMixin:
    - ae2helpers$cancelGhost(): SDL3 (0 || 1 -> 1 || 3).
13. com/moakiee/ae2lt/client/machine/LargeFactoryScreen:
    - mouseClicked(): SDL3 (0 -> 1).
14. com/moakiee/ae2lt/client/machine/MatrixPortScreen:
    - mouseClicked(): warehouse arrows (0 -> 1), search clear (1 -> 3), scrollbar drag kept (1).
15. com/moakiee/ae2lt/client/multiblock/MultiblockPreviewScreen:
    - mouseClicked() / mouseReleased(): SDL3 (0 -> 1) and pass 1 to handleMouseClick().
16. com/moakiee/ae2lt/integration/recipeviewer/multiblock/InteractiveMultiblockPreview:
    - handleMouseClick() / handleMouseDragged(): SDL3 (0 -> 1; middle 2 preserved).
17. com/ultramega/ae2importexportcard/screen/CuriosSlotPanel:
    - mouseClicked(): SDL3 (0 -> 1, 1 -> 3).
18. com/ultramega/ae2importexportcard/screen/UpgradeScreen:
    - mouseReleased(): SDL3 (0 -> 1, 1 -> 3).
    - mouseDragged(): remap SDL3 button via OalgoAe2AuditOpt.sdlToContainerButton before slotClicked().
19. com/lhy/wcwt/client/gui/widgets/BulkCompressionCutoffButton:
    - mouseClicked(): SDL3 (0 -> 1, 1 -> 3).
20. com/lhy/wcwt/client/gui/WcwtOnboardingOverlay:
    - mouseClicked(): SDL3 (0 -> 1).
21. com/lhy/wcwt/client/gui/panels/CosmeticArmorPanel:
    - mouseClicked(): SDL3 (0 -> 1).
22. com/lhy/wcwt/client/gui/panels/ResonatingLightningPatternCodingPanel:
    - mouseClicked(): SDL3 (0 -> 1).
23. com/lhy/wcwt/client/gui/panels/AdvancedCodingPanel:
    - mouseClicked() / mouseReleased(): SDL3 (0 || 1 -> 1 || 3).
    - handleReplaceGhostClick() / handleCellGridClick(): SDL3 (0 -> 1).
24. com/lhy/wcwt/client/gui/panels/DrivePanel:
    - mouseClicked(): search clear (1 -> 3), prio/header (0 -> 1), open drawer (1 -> 3), cell (0 || 1 -> 1 || 3).
    - clickDrawer(): fuzzy/cutoff (1 -> 3), config set (0 -> 1).
    - mouseDragged(): (0 -> 1).
25. com/lhy/wcwt/client/WirelessComprehensiveWorkTerminalScreen:
    - mouseClicked(): manualResult (0 || 1 -> 1 || 3) + sdlToContainerButton remap for
      dispatchManualWorkspaceResultClick; search/mapping clear (1 -> 3);
      preparePatternProviderSlotClick (0 || 1 -> 1 || 3); anvil/curio/toolkit/patternMgmt/
      stonecutter/manualStonecutter/quickInsert/lockedCache (0 -> 1).
    - handleToolkitMemoryClick(): (0 -> 1, 0 || 1 -> 1 || 3).
26. com/lhy/wcwt/helpers/WcwtWirelessFeatures:
    - Guard debugMagnet(...) calls behind DEBUG_MAGNET in tickMagnet, canInsertPickup,
      findTerminalTarget, and insertPickupIntoME (eliminates per-tick describeStack + Object[] churn).
    - Reuse static OALGO_EMPTY_RESTOCK (HashMap) in syncRestockAmounts and static OALGO_EMPTY_TAG
      (CompoundTag) in createFilter.
    - Null-check AEItemKey.of(stack) in insertPickupIntoME.

OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, explicit Opcodes.F_NEW frames, ClassWriter.COMPUTE_MAXS,
CheckClassAdapter, and BasicVerifier; preserves ZIP_STORED on META-INF/jarjar/*.jar; deterministic
timestamps; atomic rewrite.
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

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, sha256_file, verify_zip_integrity

FIXED_DT = (2026, 1, 1, 0, 0, 0)
MARKER_ENTRY = "appeng/util/OalgoAe2AuditOpt.class"

HELPER_ENTRIES = (
    "appeng/util/OalgoAe2AuditOpt.class",
    "com/extendedae_plus/util/OalgoFieldCache.class",
    "com/extendedae_plus/server/OalgoJeiSyncOpt.class",
    "com/extendedae_plus/util/wireless/OalgoFtbTeamsCache.class",
)

TARGET_CLASSES = (
    "appeng/me/service/helpers/NetworkCraftingProviders$PatternsForKey.class",
    "appeng/me/service/CraftingService.class",
    "appeng/client/gui/widgets/InfoBar.class",
    "net/pedroksl/advanced_ae/gui/quantumcomputer/InfoBar.class",
    "gripe/_90/megacells/item/cell/BulkCellInventory.class",
    "com/almostreliable/merequester/client/abstraction/AbstractRequesterScreen.class",
    "com/glodblock/github/extendedae/client/gui/widget/WorldDisplay.class",
    "com/extendedae_plus/mixin/ae2/client/gui/AEBaseScreenMixin.class",
    "com/extendedae_plus/mixin/extendedae/client/gui/GuiExPatternTerminalMixin.class",
    "com/extendedae_plus/server/JeiSyncManager.class",
    "com/extendedae_plus/util/wireless/WirelessTeamUtil.class",
    "rearth/ae2helpers/mixin/crafter/GhostSlotInteractionMixin.class",
    "com/moakiee/ae2lt/client/machine/LargeFactoryScreen.class",
    "com/moakiee/ae2lt/client/machine/MatrixPortScreen.class",
    "com/moakiee/ae2lt/client/multiblock/MultiblockPreviewScreen.class",
    "com/moakiee/ae2lt/integration/recipeviewer/multiblock/InteractiveMultiblockPreview.class",
    "com/ultramega/ae2importexportcard/screen/CuriosSlotPanel.class",
    "com/ultramega/ae2importexportcard/screen/UpgradeScreen.class",
    "com/lhy/wcwt/client/gui/widgets/BulkCompressionCutoffButton.class",
    "com/lhy/wcwt/client/gui/WcwtOnboardingOverlay.class",
    "com/lhy/wcwt/client/gui/panels/CosmeticArmorPanel.class",
    "com/lhy/wcwt/client/gui/panels/ResonatingLightningPatternCodingPanel.class",
    "com/lhy/wcwt/client/gui/panels/AdvancedCodingPanel.class",
    "com/lhy/wcwt/client/gui/panels/DrivePanel.class",
    "com/lhy/wcwt/client/WirelessComprehensiveWorkTerminalScreen.class",
    "com/lhy/wcwt/helpers/WcwtWirelessFeatures.class",
)

STUB_FILES: dict[str, str] = {
    "net/minecraft/client/gui/Font.java": """
package net.minecraft.client.gui;
public class Font {}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.gui.Font;
public class Minecraft {
    public Font font;
    public static Minecraft getInstance() { return null; }
}
""",
    "appeng/client/gui/style/ScreenStyle.java": """
package appeng.client.gui.style;
public class ScreenStyle {}
""",
    "appeng/api/stacks/AEKey.java": """
package appeng.api.stacks;
public abstract class AEKey {}
""",
    "appeng/api/storage/AEKeyFilter.java": """
package appeng.api.storage;
import appeng.api.stacks.AEKey;
public interface AEKeyFilter {
    static AEKeyFilter none() { return null; }
    boolean matches(AEKey key);
}
""",
    "it/unimi/dsi/fastutil/objects/ObjectIterator.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Iterator;
public interface ObjectIterator<K> extends Iterator<K> {}
""",
    "it/unimi/dsi/fastutil/objects/ObjectSet.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Set;
public interface ObjectSet<K> extends Set<K> {
    @Override ObjectIterator<K> iterator();
}
""",
    "it/unimi/dsi/fastutil/objects/Object2LongMap.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Map;
public interface Object2LongMap<K> {
    interface Entry<K> {
        K getKey();
        long getLongValue();
    }
    interface FastEntrySet<K> extends ObjectSet<Entry<K>> {
        ObjectIterator<Entry<K>> fastIterator();
    }
    long getLong(Object key);
    long put(K key, long value);
    long removeLong(Object key);
    void defaultReturnValue(long rv);
    void clear();
    boolean isEmpty();
    FastEntrySet<K> object2LongEntrySet();
}
""",
    "it/unimi/dsi/fastutil/objects/Object2LongOpenHashMap.java": """
package it.unimi.dsi.fastutil.objects;
public class Object2LongOpenHashMap<K> implements Object2LongMap<K> {
    public Object2LongOpenHashMap() {}
    @Override public long getLong(Object key) { return 0L; }
    @Override public long put(K key, long value) { return 0L; }
    @Override public long removeLong(Object key) { return 0L; }
    @Override public void defaultReturnValue(long rv) {}
    @Override public void clear() {}
    @Override public boolean isEmpty() { return true; }
    @Override public FastEntrySet<K> object2LongEntrySet() { return null; }
}
""",
    "appeng/api/stacks/KeyCounter.java": """
package appeng.api.stacks;
import it.unimi.dsi.fastutil.objects.Object2LongMap;
import java.util.Iterator;
public final class KeyCounter implements Iterable<Object2LongMap.Entry<AEKey>> {
    public long get(AEKey key) { return 0L; }
    @Override public Iterator<Object2LongMap.Entry<AEKey>> iterator() { return null; }
}
""",
    "appeng/api/storage/MEStorage.java": """
package appeng.api.storage;
import appeng.api.stacks.KeyCounter;
public interface MEStorage {
    KeyCounter getAvailableStacks();
}
""",
    "appeng/api/networking/storage/IStorageService.java": """
package appeng.api.networking.storage;
import appeng.api.storage.MEStorage;
public interface IStorageService {
    MEStorage getInventory();
}
""",
    "appeng/api/networking/crafting/ICraftingService.java": """
package appeng.api.networking.crafting;
import appeng.api.stacks.AEKey;
import appeng.api.storage.AEKeyFilter;
import java.util.Set;
public interface ICraftingService {
    Set<AEKey> getCraftables(AEKeyFilter filter);
}
""",
    "appeng/api/networking/IGrid.java": """
package appeng.api.networking;
import appeng.api.networking.crafting.ICraftingService;
import appeng.api.networking.storage.IStorageService;
public interface IGrid {
    IStorageService getStorageService();
    ICraftingService getCraftingService();
}
""",
    "net/minecraft/network/chat/Component.java": """
package net.minecraft.network.chat;
public interface Component {
    static MutableComponent literal(String text) { return null; }
}
""",
    "net/minecraft/network/chat/MutableComponent.java": """
package net.minecraft.network.chat;
public interface MutableComponent extends Component {}
""",
    "net/minecraft/network/protocol/common/custom/CustomPacketPayload.java": """
package net.minecraft.network.protocol.common.custom;
public interface CustomPacketPayload {}
""",
    "net/minecraft/world/entity/player/Player.java": """
package net.minecraft.world.entity.player;
import java.util.UUID;
import net.minecraft.network.chat.Component;
public class Player {
    public UUID getUUID() { return null; }
    public Component getName() { return null; }
}
""",
    "net/minecraft/server/level/ServerPlayer.java": """
package net.minecraft.server.level;
import net.minecraft.world.entity.player.Player;
public class ServerPlayer extends Player {}
""",
    "net/minecraft/server/players/PlayerList.java": """
package net.minecraft.server.players;
import java.util.UUID;
import net.minecraft.server.level.ServerPlayer;
public class PlayerList {
    public ServerPlayer getPlayer(UUID uuid) { return null; }
}
""",
    "net/minecraft/server/MinecraftServer.java": """
package net.minecraft.server;
import net.minecraft.server.players.PlayerList;
public class MinecraftServer {
    public PlayerList getPlayerList() { return null; }
}
""",
    "net/minecraft/server/level/ServerLevel.java": """
package net.minecraft.server.level;
import net.minecraft.server.MinecraftServer;
public class ServerLevel {
    public MinecraftServer getServer() { return null; }
}
""",
    "net/neoforged/neoforge/event/tick/PlayerTickEvent.java": """
package net.neoforged.neoforge.event.tick;
import net.minecraft.world.entity.player.Player;
public class PlayerTickEvent {
    public static class Post extends PlayerTickEvent {
        public Player getEntity() { return null; }
    }
}
""",
    "net/neoforged/neoforge/network/PacketDistributor.java": """
package net.neoforged.neoforge.network;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.server.level.ServerPlayer;
public final class PacketDistributor {
    public static void sendToPlayer(ServerPlayer p, CustomPacketPayload payload, CustomPacketPayload... more) {}
}
""",
    "com/extendedae_plus/util/wireless/WirelessTerminalLocator.java": """
package com.extendedae_plus.util.wireless;
import appeng.api.networking.IGrid;
import net.minecraft.world.entity.player.Player;
public final class WirelessTerminalLocator {
    public static final class LocatedTerminal {}
    public static LocatedTerminal find(Player player) { return null; }
    public static IGrid getConnectedGrid(Player player, LocatedTerminal loc) { return null; }
}
""",
    "com/extendedae_plus/network/jei/SyncNetworkInventoryS2CPacket.java": """
package com.extendedae_plus.network.jei;
import appeng.api.stacks.AEKey;
import java.util.List;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
public final class SyncNetworkInventoryS2CPacket implements CustomPacketPayload {
    public static final class Entry {
        public Entry(long serial, AEKey key, long amount, boolean craftable) {}
    }
    public SyncNetworkInventoryS2CPacket(boolean fullUpdate, List<Entry> entries) {}
}
""",
}

HELPER_FILES: dict[str, str] = {
    "appeng/util/OalgoAe2AuditOpt.java": """
package appeng.util;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
public final class OalgoAe2AuditOpt {
    private OalgoAe2AuditOpt() {}
    public static int sdlToContainerButton(int button) {
        if (button == 1) return 0;
        if (button == 3) return 1;
        if (button == 2) return 2;
        return button;
    }
    public static List<Object> sortAndDedupe(Object[] pats, int[] prios) {
        int n = pats.length;
        if (n == 0) {
            return Collections.emptyList();
        }
        if (n == 1) {
            return Collections.singletonList(pats[0]);
        }
        int[] order = new int[n];
        for (int i = 0; i < n; i++) {
            order[i] = i;
        }
        if (n <= 32) {
            for (int i = 1; i < n; i++) {
                int idx = order[i];
                int p = prios[idx];
                int j = i - 1;
                while (j >= 0 && prios[order[j]] < p) {
                    order[j + 1] = order[j];
                    j--;
                }
                order[j + 1] = idx;
            }
        } else {
            int[] aux = new int[n];
            for (int width = 1; width < n; width <<= 1) {
                for (int lo = 0; lo < n; lo += width << 1) {
                    int mid = Math.min(lo + width, n);
                    int hi = Math.min(lo + (width << 1), n);
                    int i = lo;
                    int j = mid;
                    int k = lo;
                    while (i < mid && j < hi) {
                        if (prios[order[i]] >= prios[order[j]]) {
                            aux[k++] = order[i++];
                        } else {
                            aux[k++] = order[j++];
                        }
                    }
                    while (i < mid) aux[k++] = order[i++];
                    while (j < hi) aux[k++] = order[j++];
                }
                int[] tmp = order;
                order = aux;
                aux = tmp;
            }
        }
        HashSet<Object> seen = new HashSet<>(Math.max(16, n * 2));
        ArrayList<Object> out = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            Object p = pats[order[i]];
            if (seen.add(p)) {
                out.add(p);
            }
        }
        return Collections.unmodifiableList(out);
    }
}
""",
    "com/extendedae_plus/util/OalgoFieldCache.java": """
package com.extendedae_plus.util;
import appeng.client.gui.style.ScreenStyle;
import java.lang.reflect.Field;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
public final class OalgoFieldCache {
    private static final Object MISSING_SENTINEL = null;
    private static final Field MISSING;
    private static final ConcurrentHashMap<Class<?>, ConcurrentHashMap<String, Field>> INT_AND_DECL_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Class<?>, Field> FONT_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Class<?>, Field> STYLE_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Class<?>, Field> MAX_PAGE_CACHE = new ConcurrentHashMap<>();
    static {
        try {
            MISSING = OalgoFieldCache.class.getDeclaredField("MISSING_SENTINEL");
        } catch (NoSuchFieldException e) {
            throw new ExceptionInInitializerError(e);
        }
    }
    private OalgoFieldCache() {}
    private static Field findInHierarchy(Class<?> start, String name) {
        Class<?> cur = start;
        while (cur != null && cur != Object.class) {
            try {
                Field f = cur.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (Throwable ignored) {
                cur = cur.getSuperclass();
            }
        }
        return MISSING;
    }
    private static Field findDeclared(Class<?> cls, String name) {
        try {
            Field f = cls.getDeclaredField(name);
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            return MISSING;
        }
    }
    public static int getIntField(Object target, String name, int fallback) {
        Class<?> cls = target.getClass();
        ConcurrentHashMap<String, Field> byName = INT_AND_DECL_CACHE.computeIfAbsent(cls, k -> new ConcurrentHashMap<>());
        Field f = byName.get(name);
        if (f == null) {
            f = findInHierarchy(cls, name);
            byName.putIfAbsent(name, f);
        }
        if (f == MISSING) {
            return fallback;
        }
        try {
            Object v = f.get(target);
            if (v instanceof Integer i) {
                return i.intValue();
            }
        } catch (Throwable ignored) {
        }
        return fallback;
    }
    public static Font getFont(Object target) {
        Class<?> cls = target.getClass();
        Field f = FONT_CACHE.get(cls);
        if (f == null) {
            f = findInHierarchy(cls, "font");
            FONT_CACHE.putIfAbsent(cls, f);
        }
        if (f != MISSING) {
            try {
                Object v = f.get(target);
                if (v instanceof Font font) {
                    return font;
                }
            } catch (Throwable ignored) {
            }
        }
        return Minecraft.getInstance().font;
    }
    public static ScreenStyle getStyle(Object target) {
        Class<?> cls = target.getClass();
        Field f = STYLE_CACHE.get(cls);
        if (f == null) {
            f = findDeclared(cls, "style");
            STYLE_CACHE.putIfAbsent(cls, f);
        }
        if (f != MISSING) {
            try {
                Object v = f.get(target);
                if (v instanceof ScreenStyle style) {
                    return style;
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }
    public static int getMaxPageLocal(Object target, int fallback) {
        Class<?> cls = target.getClass();
        Field f = MAX_PAGE_CACHE.get(cls);
        if (f == null) {
            f = findDeclared(cls, "eap$maxPageLocal");
            MAX_PAGE_CACHE.putIfAbsent(cls, f);
        }
        if (f != MISSING) {
            try {
                Object v = f.get(target);
                if (v instanceof Integer i) {
                    return Math.max(1, i.intValue());
                }
            } catch (Throwable ignored) {
            }
        }
        return fallback;
    }
}
""",
    "com/extendedae_plus/server/OalgoJeiSyncOpt.java": """
package com.extendedae_plus.server;
import appeng.api.networking.IGrid;
import appeng.api.networking.crafting.ICraftingService;
import appeng.api.stacks.AEKey;
import appeng.api.stacks.KeyCounter;
import appeng.api.storage.AEKeyFilter;
import appeng.api.storage.MEStorage;
import com.extendedae_plus.network.jei.SyncNetworkInventoryS2CPacket;
import com.extendedae_plus.util.wireless.WirelessTerminalLocator;
import it.unimi.dsi.fastutil.objects.Object2LongMap;
import it.unimi.dsi.fastutil.objects.Object2LongOpenHashMap;
import it.unimi.dsi.fastutil.objects.ObjectIterator;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import net.neoforged.neoforge.network.PacketDistributor;
public final class OalgoJeiSyncOpt {
    private static final int SYNC_INTERVAL_TICKS = 20;
    private static final int MAX_ENTRIES_PER_PACKET = 8192;
    private static final HashMap<UUID, OptState> STATES = new HashMap<>();
    private static final class OptState {
        int tickCounter;
        boolean wasConnected;
        boolean disconnectedStateSent;
        long nextSerial = 1L;
        final Object2LongOpenHashMap<AEKey> serials = new Object2LongOpenHashMap<>();
        final Object2LongOpenHashMap<AEKey> amounts = new Object2LongOpenHashMap<>();
        final HashSet<AEKey> craftables = new HashSet<>();
        final HashSet<AEKey> seen = new HashSet<>();
        OptState() {
            serials.defaultReturnValue(-1L);
            amounts.defaultReturnValue(0L);
        }
        void reset() {
            wasConnected = false;
            resetSnapshot();
        }
        void resetSnapshot() {
            serials.clear();
            amounts.clear();
            craftables.clear();
            nextSerial = 1L;
        }
    }
    private OalgoJeiSyncOpt() {}
    public static void remove(UUID uuid) {
        if (uuid != null) {
            STATES.remove(uuid);
        }
    }
    public static void onPlayerTick(PlayerTickEvent.Post event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) {
            return;
        }
        UUID uuid = player.getUUID();
        OptState state = STATES.get(uuid);
        if (state == null) {
            state = new OptState();
            STATES.put(uuid, state);
        }
        if (++state.tickCounter < SYNC_INTERVAL_TICKS) {
            return;
        }
        state.tickCounter = 0;
        WirelessTerminalLocator.LocatedTerminal located = WirelessTerminalLocator.find(player);
        IGrid grid = WirelessTerminalLocator.getConnectedGrid(player, located);
        if (grid == null) {
            if (!state.disconnectedStateSent) {
                sendClear(player);
                state.reset();
                state.disconnectedStateSent = true;
            }
            return;
        }
        MEStorage storage = grid.getStorageService().getInventory();
        ICraftingService crafting = grid.getCraftingService();
        KeyCounter available = storage.getAvailableStacks();
        Set<AEKey> craftables = crafting.getCraftables(AEKeyFilter.none());
        boolean fullUpdate = !state.wasConnected;
        List<SyncNetworkInventoryS2CPacket.Entry> entries;
        if (fullUpdate) {
            entries = buildFull(state, available, craftables);
        } else {
            entries = buildDiff(state, available, craftables);
        }
        sendEntries(player, fullUpdate, entries);
        state.wasConnected = true;
        state.disconnectedStateSent = false;
    }
    private static List<SyncNetworkInventoryS2CPacket.Entry> buildFull(OptState state, KeyCounter available, Set<AEKey> craftables) {
        state.resetSnapshot();
        ArrayList<SyncNetworkInventoryS2CPacket.Entry> out = new ArrayList<>();
        for (Object2LongMap.Entry<AEKey> entry : available) {
            AEKey key = entry.getKey();
            long amount = entry.getLongValue();
            boolean craft = craftables.contains(key);
            if (amount == 0L && craft) {
                continue;
            }
            long serial = state.nextSerial++;
            state.serials.put(key, serial);
            state.amounts.put(key, amount);
            if (craft) {
                state.craftables.add(key);
            }
            out.add(new SyncNetworkInventoryS2CPacket.Entry(serial, key, amount, craft));
        }
        for (AEKey key : craftables) {
            if (available.get(key) != 0L) {
                continue;
            }
            long serial = state.nextSerial++;
            state.serials.put(key, serial);
            state.amounts.put(key, 0L);
            state.craftables.add(key);
            out.add(new SyncNetworkInventoryS2CPacket.Entry(serial, key, 0L, true));
        }
        return out;
    }
    private static List<SyncNetworkInventoryS2CPacket.Entry> buildDiff(OptState state, KeyCounter available, Set<AEKey> craftables) {
        ArrayList<SyncNetworkInventoryS2CPacket.Entry> out = new ArrayList<>();
        HashSet<AEKey> seen = state.seen;
        seen.clear();
        try {
            for (Object2LongMap.Entry<AEKey> entry : available) {
                AEKey key = entry.getKey();
                long amount = entry.getLongValue();
                boolean craft = craftables.contains(key);
                if (amount == 0L && craft) {
                    continue;
                }
                seen.add(key);
                processDiffKey(state, out, key, amount, craft);
            }
            for (AEKey key : craftables) {
                if (seen.add(key)) {
                    processDiffKey(state, out, key, available.get(key), true);
                }
            }
            ObjectIterator<Object2LongMap.Entry<AEKey>> it = state.serials.object2LongEntrySet().fastIterator();
            while (it.hasNext()) {
                Object2LongMap.Entry<AEKey> prev = it.next();
                AEKey key = prev.getKey();
                if (!seen.contains(key)) {
                    out.add(new SyncNetworkInventoryS2CPacket.Entry(prev.getLongValue(), null, 0L, false));
                    state.amounts.removeLong(key);
                    state.craftables.remove(key);
                    it.remove();
                }
            }
        } finally {
            seen.clear();
        }
        return out;
    }
    private static void processDiffKey(OptState state, List<SyncNetworkInventoryS2CPacket.Entry> out, AEKey key, long amount, boolean craft) {
        long serial = state.serials.getLong(key);
        if (serial < 0L) {
            serial = state.nextSerial++;
            state.serials.put(key, serial);
            out.add(new SyncNetworkInventoryS2CPacket.Entry(serial, key, amount, craft));
        } else {
            long prevAmt = state.amounts.getLong(key);
            boolean prevCraft = state.craftables.contains(key);
            if (prevAmt != amount || prevCraft != craft) {
                out.add(new SyncNetworkInventoryS2CPacket.Entry(serial, null, amount, craft));
            }
        }
        state.amounts.put(key, amount);
        if (craft) {
            state.craftables.add(key);
        } else {
            state.craftables.remove(key);
        }
    }
    private static void sendEntries(ServerPlayer player, boolean fullUpdate, List<SyncNetworkInventoryS2CPacket.Entry> entries) {
        if (entries.isEmpty()) {
            if (fullUpdate) {
                sendClear(player);
            }
            return;
        }
        int size = entries.size();
        for (int i = 0; i < size; i += MAX_ENTRIES_PER_PACKET) {
            int end = Math.min(i + MAX_ENTRIES_PER_PACKET, size);
            PacketDistributor.sendToPlayer(player, new SyncNetworkInventoryS2CPacket(fullUpdate && i == 0, List.copyOf(entries.subList(i, end))));
        }
    }
    private static void sendClear(ServerPlayer player) {
        PacketDistributor.sendToPlayer(player, new SyncNetworkInventoryS2CPacket(true, Collections.emptyList()));
    }
}
""",
    "com/extendedae_plus/util/wireless/OalgoFtbTeamsCache.java": """
package com.extendedae_plus.util.wireless;
import java.lang.reflect.Method;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
public final class OalgoFtbTeamsCache {
    private static volatile boolean apiFailed;
    private static volatile Method apiMethod;
    private static volatile Method isManagerLoadedMethod;
    private static volatile Method getManagerMethod;
    private static volatile Method getTeamForPlayerIDMethod;
    private static volatile Method getTeamIdMethod;
    private static volatile Method getNameMethod;
    private OalgoFtbTeamsCache() {}
    private static Object getApi() throws Exception {
        if (apiFailed) {
            return null;
        }
        Method m = apiMethod;
        if (m == null) {
            synchronized (OalgoFtbTeamsCache.class) {
                if (apiFailed) {
                    return null;
                }
                m = apiMethod;
                if (m == null) {
                    try {
                        Class<?> cls = Class.forName("dev.ftb.mods.ftbteams.api.FTBTeamsAPI");
                        m = cls.getMethod("api");
                        apiMethod = m;
                    } catch (Throwable t) {
                        apiFailed = true;
                        return null;
                    }
                }
            }
        }
        Object api = m.invoke(null);
        if (api == null) {
            return null;
        }
        if (isManagerLoadedMethod == null) {
            isManagerLoadedMethod = api.getClass().getMethod("isManagerLoaded");
        }
        if (getManagerMethod == null) {
            getManagerMethod = api.getClass().getMethod("getManager");
        }
        return api;
    }
    private static Object getTeamIfPresent(Object api, UUID playerUuid) throws Exception {
        Boolean loaded = (Boolean) isManagerLoadedMethod.invoke(api);
        if (loaded == null || !loaded.booleanValue()) {
            return Boolean.FALSE;
        }
        Object manager = getManagerMethod.invoke(api);
        if (manager == null) {
            return null;
        }
        Method lookup = getTeamForPlayerIDMethod;
        if (lookup == null) {
            lookup = manager.getClass().getMethod("getTeamForPlayerID", UUID.class);
            getTeamForPlayerIDMethod = lookup;
        }
        Object optObj = lookup.invoke(manager, playerUuid);
        if (optObj instanceof Optional<?> opt && opt.isPresent()) {
            return opt.get();
        }
        return null;
    }
    private static boolean hasOnlinePlayer(ServerLevel level, UUID uuid) {
        return level.getServer().getPlayerList().getPlayer(uuid) != null;
    }
    private static Component fallbackName(ServerLevel level, UUID uuid) {
        ServerPlayer sp = level.getServer().getPlayerList().getPlayer(uuid);
        if (sp != null) {
            return sp.getName();
        }
        return Component.literal(uuid.toString());
    }
    public static UUID getTeamUUID(ServerLevel level, UUID uuid) {
        try {
            Object api = getApi();
            if (api == null) {
                return uuid;
            }
            Object team = getTeamIfPresent(api, uuid);
            if (team == null || team == Boolean.FALSE) {
                return uuid;
            }
            Method tid = getTeamIdMethod;
            if (tid == null) {
                tid = team.getClass().getMethod("getTeamId");
                getTeamIdMethod = tid;
            }
            Object id = tid.invoke(team);
            if (id instanceof UUID u) {
                return u;
            }
        } catch (Exception ignored) {
        }
        return uuid;
    }
    public static Component getTeamName(ServerLevel level, UUID uuid) {
        try {
            Object api = getApi();
            if (api != null) {
                Object team = getTeamIfPresent(api, uuid);
                if (team == Boolean.FALSE) {
                    return fallbackName(level, uuid);
                }
                if (team == null) {
                    return Component.literal(uuid.toString());
                }
                Method nm = getNameMethod;
                if (nm == null) {
                    nm = team.getClass().getMethod("getName");
                    getNameMethod = nm;
                }
                Object comp = nm.invoke(team);
                if (comp instanceof Component c) {
                    return c;
                }
            }
        } catch (Exception ignored) {
        }
        return fallbackName(level, uuid);
    }
    public static boolean hasTeamOwner(ServerLevel level, UUID uuid) {
        try {
            Object api = getApi();
            if (api != null) {
                Object team = getTeamIfPresent(api, uuid);
                if (team == Boolean.FALSE || team == null) {
                    return hasOnlinePlayer(level, uuid);
                }
                return true;
            }
        } catch (Exception ignored) {
        }
        return hasOnlinePlayer(level, uuid);
    }
}
""",
}

PATCHER_JAVA = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Ae2SuiteAuditPatcher {
    private static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    private static final String OPT = "appeng/util/OalgoAe2AuditOpt";
    private static final String FC = "com/extendedae_plus/util/OalgoFieldCache";
    private static final String JEI = "com/extendedae_plus/server/OalgoJeiSyncOpt";
    private static final String FTB = "com/extendedae_plus/util/wireless/OalgoFtbTeamsCache";

    public static void main(String[] args) throws Exception {
        Path inDir = Path.of(args[0]);
        Path outDir = Path.of(args[1]);
        Files.createDirectories(outDir);

        patch(inDir, outDir, "appeng/me/service/helpers/NetworkCraftingProviders$PatternsForKey.class", Ae2SuiteAuditPatcher::patchPatternsForKey);
        patch(inDir, outDir, "appeng/me/service/CraftingService.class", Ae2SuiteAuditPatcher::patchCraftingService);
        patch(inDir, outDir, "appeng/client/gui/widgets/InfoBar.class", Ae2SuiteAuditPatcher::patchInfoBar);
        patch(inDir, outDir, "net/pedroksl/advanced_ae/gui/quantumcomputer/InfoBar.class", Ae2SuiteAuditPatcher::patchAdvInfoBar);
        patch(inDir, outDir, "gripe/_90/megacells/item/cell/BulkCellInventory.class", Ae2SuiteAuditPatcher::patchBulkCellInventory);
        patch(inDir, outDir, "com/almostreliable/merequester/client/abstraction/AbstractRequesterScreen.class", Ae2SuiteAuditPatcher::patchAbstractRequesterScreen);
        patch(inDir, outDir, "com/glodblock/github/extendedae/client/gui/widget/WorldDisplay.class", Ae2SuiteAuditPatcher::patchWorldDisplay);
        patch(inDir, outDir, "com/extendedae_plus/mixin/ae2/client/gui/AEBaseScreenMixin.class", Ae2SuiteAuditPatcher::patchAEBaseScreenMixin);
        patch(inDir, outDir, "com/extendedae_plus/mixin/extendedae/client/gui/GuiExPatternTerminalMixin.class", Ae2SuiteAuditPatcher::patchGuiExPatternTerminalMixin);
        patch(inDir, outDir, "com/extendedae_plus/server/JeiSyncManager.class", Ae2SuiteAuditPatcher::patchJeiSyncManager);
        patch(inDir, outDir, "com/extendedae_plus/util/wireless/WirelessTeamUtil.class", Ae2SuiteAuditPatcher::patchWirelessTeamUtil);
        patch(inDir, outDir, "rearth/ae2helpers/mixin/crafter/GhostSlotInteractionMixin.class", Ae2SuiteAuditPatcher::patchGhostSlotMixin);
        patch(inDir, outDir, "com/moakiee/ae2lt/client/machine/LargeFactoryScreen.class", Ae2SuiteAuditPatcher::patchLargeFactoryScreen);
        patch(inDir, outDir, "com/moakiee/ae2lt/client/machine/MatrixPortScreen.class", Ae2SuiteAuditPatcher::patchMatrixPortScreen);
        patch(inDir, outDir, "com/moakiee/ae2lt/client/multiblock/MultiblockPreviewScreen.class", Ae2SuiteAuditPatcher::patchMultiblockPreviewScreen);
        patch(inDir, outDir, "com/moakiee/ae2lt/integration/recipeviewer/multiblock/InteractiveMultiblockPreview.class", Ae2SuiteAuditPatcher::patchInteractivePreview);
        patch(inDir, outDir, "com/ultramega/ae2importexportcard/screen/CuriosSlotPanel.class", Ae2SuiteAuditPatcher::patchCuriosSlotPanel);
        patch(inDir, outDir, "com/ultramega/ae2importexportcard/screen/UpgradeScreen.class", Ae2SuiteAuditPatcher::patchUpgradeScreen);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/widgets/BulkCompressionCutoffButton.class", Ae2SuiteAuditPatcher::patchBulkCutoffButton);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/WcwtOnboardingOverlay.class", Ae2SuiteAuditPatcher::patchOnboardingOverlay);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/panels/CosmeticArmorPanel.class", Ae2SuiteAuditPatcher::patchCosmeticArmorPanel);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/panels/ResonatingLightningPatternCodingPanel.class", Ae2SuiteAuditPatcher::patchResonatingPanel);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/panels/AdvancedCodingPanel.class", Ae2SuiteAuditPatcher::patchAdvancedCodingPanel);
        patch(inDir, outDir, "com/lhy/wcwt/client/gui/panels/DrivePanel.class", Ae2SuiteAuditPatcher::patchDrivePanel);
        patch(inDir, outDir, "com/lhy/wcwt/client/WirelessComprehensiveWorkTerminalScreen.class", Ae2SuiteAuditPatcher::patchWcwtScreen);
        patch(inDir, outDir, "com/lhy/wcwt/helpers/WcwtWirelessFeatures.class", Ae2SuiteAuditPatcher::patchWcwtFeatures);
        System.out.println("PATCHED_ALL=26");
    }

    @FunctionalInterface
    interface Patcher { void apply(ClassNode cn); }

    private static void patch(Path inDir, Path outDir, String rel, Patcher p) throws Exception {
        byte[] raw = Files.readAllBytes(inDir.resolve(rel));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        p.apply(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(rel, out);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, out);
    }

    private static void verifyClass(String rel, byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            try {
                new Analyzer<BasicValue>(new BasicVerifier()).analyze(check.name, mn);
            } catch (Throwable t) {
                throw new IllegalStateException("BasicVerifier failed on " + rel + "#" + mn.name + mn.desc + ": " + t.getMessage(), t);
            }
        }
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur.getOpcode() < 0)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur.getOpcode() < 0)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean isIconst(AbstractInsnNode n, int val) {
        return n != null && n.getOpcode() == Opcodes.ICONST_0 + val;
    }

    private static int getIconst(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) {
            return op - Opcodes.ICONST_0;
        }
        return Integer.MIN_VALUE;
    }

    private static boolean isButtonCall(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && mi.owner.equals(MBE) && mi.name.equals("button") && mi.desc.equals("()I");
    }

    private static boolean isVarLoad(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == var;
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi && fi.getOpcode() == op && fi.owner.equals(owner) && fi.name.equals(name) && fi.desc.equals(desc);
    }

    private static boolean isCall(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi && mi.getOpcode() == op && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc);
    }

    private static int replaceAllButtonIfne(MethodNode mn, int varIdx, int newVal, boolean useEventCall) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean match = useEventCall ? isButtonCall(n) : isVarLoad(n, varIdx);
            if (!match) continue;
            AbstractInsnNode nx = nextReal(n);
            if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ICONST_0 + newVal));
                rep.add(new JumpInsnNode(Opcodes.IF_ICMPNE, ji.label));
                mn.instructions.insert(ji, rep);
                mn.instructions.remove(ji);
                count++;
            }
        }
        return count;
    }

    private static int replaceAllButtonIfeq(MethodNode mn, int varIdx, int newVal, boolean useEventCall) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean match = useEventCall ? isButtonCall(n) : isVarLoad(n, varIdx);
            if (!match) continue;
            AbstractInsnNode nx = nextReal(n);
            if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ICONST_0 + newVal));
                rep.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, ji.label));
                mn.instructions.insert(ji, rep);
                mn.instructions.remove(ji);
                count++;
            }
        }
        return count;
    }

    private static int replaceAllButtonCmpConst(MethodNode mn, int varIdx, int oldVal, int newVal, int jumpOp, boolean useEventCall) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean match = useEventCall ? isButtonCall(n) : isVarLoad(n, varIdx);
            if (!match) continue;
            AbstractInsnNode c = nextReal(n);
            AbstractInsnNode nx = nextReal(c);
            if (isIconst(c, oldVal) && nx instanceof JumpInsnNode ji && ji.getOpcode() == jumpOp) {
                mn.instructions.set(c, new InsnNode(Opcodes.ICONST_0 + newVal));
                count++;
            }
        }
        return count;
    }

    private static int replaceAllButtonPairs(MethodNode mn, int varIdx, boolean useEventCall) {
        // Matches: (<btn> == 0) || (<btn> == 1) in bytecode:
        // <btn> IFEQ lblTrue ; <btn> ICONST_1 IF_ICMPNE lblFalse ; lblTrue:
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean match1 = useEventCall ? isButtonCall(n) : isVarLoad(n, varIdx);
            if (!match1) continue;
            AbstractInsnNode j1 = nextReal(n);
            if (!(j1 instanceof JumpInsnNode ji1 && ji1.getOpcode() == Opcodes.IFEQ)) continue;
            AbstractInsnNode b2 = nextReal(j1);
            if (useEventCall) {
                if (!(b2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD)) continue;
                b2 = nextReal(b2);
                if (!isButtonCall(b2)) continue;
            } else {
                if (!isVarLoad(b2, varIdx)) continue;
            }
            AbstractInsnNode c1 = nextReal(b2);
            AbstractInsnNode j2 = nextReal(c1);
            if (!isIconst(c1, 1) || !(j2 instanceof JumpInsnNode ji2 && (ji2.getOpcode() == Opcodes.IF_ICMPNE || ji2.getOpcode() == Opcodes.IF_ICMPEQ))) continue;
            InsnList rep = new InsnList();
            rep.add(new InsnNode(Opcodes.ICONST_1));
            rep.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, ji1.label));
            mn.instructions.insert(ji1, rep);
            mn.instructions.remove(ji1);
            mn.instructions.set(c1, new InsnNode(Opcodes.ICONST_3));
            count++;
        }
        return count;
    }

    private static void requireEq(String ctx, int got, int exp) {
        if (got != exp) {
            throw new IllegalStateException(ctx + ": expected " + exp + " replacements, got " + got);
        }
    }

    // 1. NetworkCraftingProviders$PatternsForKey.sortPatterns()
    private static void patchPatternsForKey(ClassNode cn) {
        String owner = "appeng/me/service/helpers/NetworkCraftingProviders$PatternsForKey";
        String info = "appeng/me/service/helpers/NetworkCraftingProviders$PatternInfo";
        MethodNode mn = reqMethod(cn, "sortPatterns", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lNotEmpty = new LabelNode();
        LabelNode lNotSingle = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList ins = new InsnList();
        // Object[] arr = this.patterns.toArray();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "patterns", "Ljava/util/Set;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "toArray", "()[Ljava/lang/Object;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // if (n == 0) { sortedPatterns = Collections.emptyList(); needsSorting = false; return; }
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "sortedPatterns", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "needsSorting", "Z"));
        ins.add(new InsnNode(Opcodes.RETURN));

        // if (n == 1) { sortedPatterns = Collections.singletonList(((PatternInfo)arr[0]).pattern()); needsSorting = false; return; }
        ins.add(lNotEmpty);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{owner, "[Ljava/lang/Object;", Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNotSingle));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, info));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, info, "pattern", "()Lappeng/api/crafting/IPatternDetails;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "singletonList", "(Ljava/lang/Object;)Ljava/util/List;", false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "sortedPatterns", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "needsSorting", "Z"));
        ins.add(new InsnNode(Opcodes.RETURN));

        // Object[] pats = new Object[n]; int[] prios = new int[n];
        ins.add(lNotSingle);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{owner, "[Ljava/lang/Object;", Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new org.objectweb.asm.tree.IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{owner, "[Ljava/lang/Object;", Opcodes.INTEGER, "[Ljava/lang/Object;", "[I", Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, info));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, info, "pattern", "()Lappeng/api/crafting/IPatternDetails;", false));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "lambda$sortPatterns$0", "(L" + info + ";)I", false));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{owner, "[Ljava/lang/Object;", Opcodes.INTEGER, "[Ljava/lang/Object;", "[I", Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "sortAndDedupe", "([Ljava/lang/Object;[I)Ljava/util/List;", false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "sortedPatterns", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "needsSorting", "Z"));
        ins.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.add(ins);
    }

    // 2. CraftingService.onServerEndTick()
    private static void patchCraftingService(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onServerEndTick", "()V");
        FieldInsnNode targetGet = null;
        AbstractInsnNode popNode = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isField(n, Opcodes.GETFIELD, "appeng/me/service/CraftingService", "craftingLinks", "Ljava/util/Map;")) {
                AbstractInsnNode a1 = prevReal(n);
                AbstractInsnNode n1 = nextReal(n);
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && isCall(n1, Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;")) {
                    AbstractInsnNode cur = n1;
                    while (cur != null && cur.getOpcode() != Opcodes.POP) cur = nextReal(cur);
                    if (cur != null) {
                        targetGet = (FieldInsnNode) n;
                        popNode = cur;
                        break;
                    }
                }
            }
        }
        if (targetGet == null || popNode == null) {
            throw new IllegalStateException("CraftingService.craftingLinks removeIf anchor not found");
        }
        AbstractInsnNode aload0 = prevReal(targetGet);
        LabelNode skipLbl = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "appeng/me/service/CraftingService", "craftingLinks", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, skipLbl));
        mn.instructions.insertBefore(aload0, guard);

        InsnList after = new InsnList();
        after.add(skipLbl);
        after.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"appeng/me/service/CraftingService"}, 0, new Object[]{}));
        mn.instructions.insert(popNode, after);
    }

    private static void patchInfoBarCommon(ClassNode cn, String widgetClass) {
        MethodNode mn = reqMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        mn.localVariables = null;
        AbstractInsnNode start = mn.instructions.getFirst();
        while (start != null && start.getOpcode() < 0) start = start.getNext();
        AbstractInsnNode istore4 = null;
        for (AbstractInsnNode n = start; n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 4) {
                istore4 = n;
                break;
            }
        }
        if (start == null || istore4 == null) {
            throw new IllegalStateException(cn.name + ".render stream anchor not found");
        }
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == istore4) break;
            cur = next;
        }
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locals = new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        InsnList ins = new InsnList();
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "widgets", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, widgetClass));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, widgetClass, "getHeight", "()I", true));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNext));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lNext));
        // pop duplicate when <= max
        LabelNode lInc = new LabelNode();
        ins.remove(ins.getLast()); // remove goto lNext
        ins.add(new JumpInsnNode(Opcodes.GOTO, lInc));
        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 1, new Object[]{Opcodes.INTEGER}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(lInc);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        ins.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        mn.instructions.insert(ins);
    }

    // 3. appeng/client/gui/widgets/InfoBar
    private static void patchInfoBar(ClassNode cn) {
        patchInfoBarCommon(cn, "appeng/client/gui/widgets/InfoBar$Widget");
    }

    // 4. net/pedroksl/advanced_ae/gui/quantumcomputer/InfoBar
    private static void patchAdvInfoBar(ClassNode cn) {
        patchInfoBarCommon(cn, "net/pedroksl/advanced_ae/gui/quantumcomputer/InfoBar$Widget");
    }

    // 5. gripe/_90/megacells/item/cell/BulkCellInventory.getAvailableStacks
    private static void patchBulkCellInventory(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getAvailableStacks", "(Lappeng/api/stacks/KeyCounter;)V");
        mn.localVariables = null;
        AbstractInsnNode streamStart = null;
        AbstractInsnNode forEachEnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isField(n, Opcodes.GETFIELD, cn.name, "compressedStacks", "Ljava/util/Map;")
                    && isCall(nextReal(n), Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;")) {
                streamStart = prevReal(n); // aload_0
                AbstractInsnNode cur = n;
                while (cur != null && !isCall(cur, Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach", "(Ljava/util/function/Consumer;)V")) {
                    cur = cur.getNext();
                }
                forEachEnd = cur;
                break;
            }
        }
        if (streamStart == null || forEachEnd == null) {
            throw new IllegalStateException("BulkCellInventory stream anchor not found");
        }
        AbstractInsnNode afterForEach = forEachEnd.getNext();
        LabelNode existingEnd = null;
        for (AbstractInsnNode k = afterForEach; k != null && k.getOpcode() < 0; k = k.getNext()) {
            if (k instanceof LabelNode ln) {
                existingEnd = ln;
                break;
            }
        }
        AbstractInsnNode cur = streamStart;
        AbstractInsnNode insertAfter = streamStart.getPrevious();
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == forEachEnd) break;
            cur = next;
        }
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = existingEnd != null ? existingEnd : new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "compressedStacks", "Ljava/util/Map;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "appeng/api/stacks/KeyCounter", "java/util/Iterator"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "appeng/api/stacks/AEItemKey"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storedItem", "Lappeng/api/stacks/AEItemKey;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "appeng/api/stacks/AEItemKey", "equals", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "appeng/api/stacks/KeyCounter", "add", "(Lappeng/api/stacks/AEKey;J)V", false));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        if (existingEnd == null) {
            ins.add(lEnd);
            ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "appeng/api/stacks/KeyCounter"}, 0, new Object[]{}));
        }
        mn.instructions.insert(insertAfter, ins);
    }

    // 6. AbstractRequesterScreen.slotClicked
    private static void patchAbstractRequesterScreen(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "slotClicked", "(Lnet/minecraft/world/inventory/Slot;IILnet/minecraft/world/inventory/ContainerInput;)V");
        requireEq("AbstractRequesterScreen.slotClicked", replaceAllButtonCmpConst(mn, 3, 3, 1, Opcodes.IF_ICMPNE, false), 1);
    }

    // 7. WorldDisplay.mouseDragged
    private static void patchWorldDisplay(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseDragged", "(L" + MBE + ";DD)Z");
        requireEq("WorldDisplay.mouseDragged 1->3", replaceAllButtonCmpConst(mn, -1, 1, 3, Opcodes.IF_ICMPNE, true), 1);
        requireEq("WorldDisplay.mouseDragged 0->1", replaceAllButtonIfne(mn, -1, 1, true), 1);
    }

    // 8. AEBaseScreenMixin
    private static void patchAEBaseScreenMixin(ClassNode cn) {
        MethodNode mLeft = reqMethod(cn, "eap$craftingCpuShiftLeftClick", "(L" + MBE + ";ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        requireEq("AEBaseScreenMixin.shiftLeft", replaceAllButtonIfne(mLeft, -1, 1, true), 1);
        MethodNode mRight = reqMethod(cn, "eap$craftingCpuShiftRightClick", "(L" + MBE + ";ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        requireEq("AEBaseScreenMixin.shiftRight", replaceAllButtonCmpConst(mRight, -1, 1, 3, Opcodes.IF_ICMPNE, true), 1);

        MethodNode mInt = reqMethod(cn, "eap$getIntField", "(Ljava/lang/Object;Ljava/lang/String;I)I");
        mInt.instructions.clear();
        mInt.tryCatchBlocks.clear();
        mInt.localVariables = null;
        mInt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mInt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mInt.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mInt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FC, "getIntField", "(Ljava/lang/Object;Ljava/lang/String;I)I", false));
        mInt.instructions.add(new InsnNode(Opcodes.IRETURN));

        MethodNode mFont = reqMethod(cn, "eap$getFont", "(Ljava/lang/Object;)Lnet/minecraft/client/gui/Font;");
        mFont.instructions.clear();
        mFont.tryCatchBlocks.clear();
        mFont.localVariables = null;
        mFont.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mFont.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FC, "getFont", "(Ljava/lang/Object;)Lnet/minecraft/client/gui/Font;", false));
        mFont.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode mStyle = reqMethod(cn, "eap$getStyle", "(Ljava/lang/Object;)Lappeng/client/gui/style/ScreenStyle;");
        mStyle.instructions.clear();
        mStyle.tryCatchBlocks.clear();
        mStyle.localVariables = null;
        mStyle.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mStyle.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FC, "getStyle", "(Ljava/lang/Object;)Lappeng/client/gui/style/ScreenStyle;", false));
        mStyle.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode mApp = reqMethod(cn, "eap$appendPageAfterPatternsLabel", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lappeng/client/gui/style/Text;Lappeng/client/gui/TextOverride;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        AbstractInsnNode ldcMax = null;
        for (AbstractInsnNode n = mApp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "eap$maxPageLocal".equals(ldc.cst)) {
                ldcMax = n;
                break;
            }
        }
        if (ldcMax == null) throw new IllegalStateException("AEBaseScreenMixin eap$maxPageLocal anchor not found");
        // Find matching try-catch wrapping ldcMax
        TryCatchBlockNode hitTc = null;
        for (TryCatchBlockNode tc : mApp.tryCatchBlocks) {
            boolean seenStart = false;
            for (AbstractInsnNode n = tc.start; n != null && n != tc.end; n = n.getNext()) {
                if (n == ldcMax) {
                    hitTc = tc;
                    break;
                }
            }
            if (hitTc != null) break;
        }
        if (hitTc == null) throw new IllegalStateException("AEBaseScreenMixin eap$maxPageLocal try-catch not found");
        // Delete [hitTc.start .. handler astore 22] inclusive
        AbstractInsnNode endDel = nextReal(hitTc.handler);
        if (!(endDel instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 22)) {
            throw new IllegalStateException("AEBaseScreenMixin handler end mismatch");
        }
        // Keep hitTc.start LabelNode (referenced by ifeq 467) and any LineNumberNode/FrameNode immediately after it.
        AbstractInsnNode keep = hitTc.start;
        for (AbstractInsnNode k = keep.getNext(); k != null && k.getOpcode() < 0; k = k.getNext()) {
            if (k instanceof LabelNode) break;
            if (k instanceof FrameNode) {
                keep = k;
                break;
            }
        }
        AbstractInsnNode cur = keep.getNext();
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            mApp.instructions.remove(cur);
            if (cur == endDel) break;
            cur = nx;
        }
        mApp.tryCatchBlocks.remove(hitTc);
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new InsnNode(Opcodes.ICONST_1));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FC, "getMaxPageLocal", "(Ljava/lang/Object;I)I", false));
        rep.add(new VarInsnNode(Opcodes.ISTORE, 21));
        mApp.instructions.insert(keep, rep);
    }

    // 9. GuiExPatternTerminalMixin.eap$onMouseClicked
    private static void patchGuiExPatternTerminalMixin(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "eap$onMouseClicked", "(L" + MBE + ";ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        requireEq("GuiExPatternTerminalMixin.eap$onMouseClicked", replaceAllButtonIfne(mn, -1, 1, true), 1);
    }

    // 10. JeiSyncManager
    private static void patchJeiSyncManager(ClassNode cn) {
        MethodNode mTick = reqMethod(cn, "onPlayerTick", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        mTick.instructions.clear();
        mTick.tryCatchBlocks.clear();
        mTick.localVariables = null;
        mTick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mTick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI, "onPlayerTick", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V", false));
        mTick.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode mLogout = reqMethod(cn, "onPlayerLogout", "(Lnet/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedOutEvent;)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mLogout.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("JeiSyncManager.onPlayerLogout RETURN not found");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedOutEvent", "getEntity", "()Lnet/minecraft/server/level/ServerPlayer;", false));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getUUID", "()Ljava/util/UUID;", false));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI, "remove", "(Ljava/util/UUID;)V", false));
        mLogout.instructions.insertBefore(ret, call);
    }

    // 11. WirelessTeamUtil
    private static void patchWirelessTeamUtil(ClassNode cn) {
        MethodNode mUuid = reqMethod(cn, "getTeamUUID", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Ljava/util/UUID;");
        mUuid.instructions.clear();
        mUuid.tryCatchBlocks.clear();
        mUuid.localVariables = null;
        mUuid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mUuid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mUuid.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FTB, "getTeamUUID", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Ljava/util/UUID;", false));
        mUuid.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode mName = reqMethod(cn, "getTeamName", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Lnet/minecraft/network/chat/Component;");
        mName.instructions.clear();
        mName.tryCatchBlocks.clear();
        mName.localVariables = null;
        mName.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mName.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mName.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FTB, "getTeamName", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Lnet/minecraft/network/chat/Component;", false));
        mName.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode mHas = reqMethod(cn, "hasTeamOwner", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Z");
        mHas.instructions.clear();
        mHas.tryCatchBlocks.clear();
        mHas.localVariables = null;
        mHas.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mHas.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mHas.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FTB, "hasTeamOwner", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Z", false));
        mHas.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    // 12. GhostSlotInteractionMixin
    private static void patchGhostSlotMixin(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "ae2helpers$cancelGhost", "(L" + MBE + ";ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        requireEq("GhostSlotInteractionMixin", replaceAllButtonPairs(mn, -1, true), 1);
    }

    // 13. LargeFactoryScreen
    private static void patchLargeFactoryScreen(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("LargeFactoryScreen.mouseClicked", replaceAllButtonIfne(mn, -1, 1, true), 1);
    }

    // 14. MatrixPortScreen
    private static void patchMatrixPortScreen(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("MatrixPortScreen.mouseClicked searchClear 1->3", replaceAllButtonCmpConst(mn, -1, 1, 3, Opcodes.IF_ICMPNE, true), 1);
        requireEq("MatrixPortScreen.mouseClicked arrows 0->1", replaceAllButtonIfne(mn, -1, 1, true), 1);
        // iload 7 == 1 scrollbar drag left intact!
    }

    // 15. MultiblockPreviewScreen
    private static void patchMultiblockPreviewScreen(ClassNode cn) {
        MethodNode mc = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("MultiblockPreviewScreen.mouseClicked", replaceAllButtonIfne(mc, -1, 1, true), 1);
        MethodNode mr = reqMethod(cn, "mouseReleased", "(L" + MBE + ";)Z");
        requireEq("MultiblockPreviewScreen.mouseReleased", replaceAllButtonIfne(mr, -1, 1, true), 1);
        int pass = 0;
        for (AbstractInsnNode n = mr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, "com/moakiee/ae2lt/integration/recipeviewer/multiblock/InteractiveMultiblockPreview", "handleMouseClick", "(DDIZ)Z")) {
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode p2 = prevReal(p1);
                if (isIconst(p1, 0) && isIconst(p2, 0)) {
                    mr.instructions.set(p2, new InsnNode(Opcodes.ICONST_1));
                    pass++;
                }
            }
        }
        requireEq("MultiblockPreviewScreen.mouseReleased handleMouseClick btn 0->1", pass, 1);
    }

    // 16. InteractiveMultiblockPreview
    private static void patchInteractivePreview(ClassNode cn) {
        MethodNode mc = reqMethod(cn, "handleMouseClick", "(DDIZ)Z");
        requireEq("InteractiveMultiblockPreview.handleMouseClick", replaceAllButtonIfne(mc, 5, 1, false), 1);
        MethodNode md = reqMethod(cn, "handleMouseDragged", "(DDIDD)Z");
        requireEq("InteractiveMultiblockPreview.handleMouseDragged ifne", replaceAllButtonIfne(md, 5, 1, false), 1);
        requireEq("InteractiveMultiblockPreview.handleMouseDragged ifeq", replaceAllButtonIfeq(md, 5, 1, false), 1);
    }

    // 17. CuriosSlotPanel
    private static void patchCuriosSlotPanel(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(DDIZ)Z");
        requireEq("CuriosSlotPanel pair", replaceAllButtonPairs(mn, 5, false), 1);
        requireEq("CuriosSlotPanel page ifne", replaceAllButtonIfne(mn, 5, 1, false), 1);
        int reset = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isVarLoad(n, 5) && isIconst(nextReal(n), 1)
                    && nextReal(nextReal(n)) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ
                    && !isVarLoad(nextReal(ji), 5)) {
                mn.instructions.set(nextReal(n), new InsnNode(Opcodes.ICONST_3));
                reset++;
            }
        }
        requireEq("CuriosSlotPanel reset 1->3", reset, 1);
    }

    // 18. UpgradeScreen
    private static void patchUpgradeScreen(ClassNode cn) {
        MethodNode mr = reqMethod(cn, "mouseReleased", "(L" + MBE + ";)Z");
        requireEq("UpgradeScreen.mouseReleased 1->3", replaceAllButtonCmpConst(mr, -1, 1, 3, Opcodes.IF_ICMPNE, true), 2);
        requireEq("UpgradeScreen.mouseReleased 0->1", replaceAllButtonIfne(mr, -1, 1, true), 2);

        MethodNode md = reqMethod(cn, "mouseDragged", "(L" + MBE + ";DD)Z");
        int mapped = 0;
        for (AbstractInsnNode n = md.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isButtonCall(n)) {
                md.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "sdlToContainerButton", "(I)I", false));
                mapped++;
            }
        }
        requireEq("UpgradeScreen.mouseDragged sdlToContainerButton", mapped, 1);
    }

    // 19. BulkCompressionCutoffButton
    private static void patchBulkCutoffButton(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("BulkCompressionCutoffButton pair", replaceAllButtonPairs(mn, 3, false), 1);
        requireEq("BulkCompressionCutoffButton 1->3", replaceAllButtonCmpConst(mn, 3, 1, 3, Opcodes.IF_ICMPNE, false), 1);
    }

    // 20. WcwtOnboardingOverlay
    private static void patchOnboardingOverlay(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(DDI)Z");
        requireEq("WcwtOnboardingOverlay", replaceAllButtonIfeq(mn, 5, 1, false), 1);
    }

    // 21. CosmeticArmorPanel
    private static void patchCosmeticArmorPanel(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("CosmeticArmorPanel", replaceAllButtonIfne(mn, -1, 1, true), 1);
    }

    // 22. ResonatingLightningPatternCodingPanel
    private static void patchResonatingPanel(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("ResonatingLightningPatternCodingPanel", replaceAllButtonIfne(mn, 7, 1, false), 2);
    }

    // 23. AdvancedCodingPanel
    private static void patchAdvancedCodingPanel(ClassNode cn) {
        MethodNode mc = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("AdvancedCodingPanel.mouseClicked pairs", replaceAllButtonPairs(mc, 7, false), 2);
        MethodNode mr = reqMethod(cn, "mouseReleased", "(L" + MBE + ";)Z");
        requireEq("AdvancedCodingPanel.mouseReleased pairs", replaceAllButtonPairs(mr, 6, false), 2);
        MethodNode h1 = reqMethod(cn, "handleReplaceGhostClick", "(DDI)Z");
        requireEq("AdvancedCodingPanel.handleReplaceGhostClick", replaceAllButtonIfne(h1, 5, 1, false), 1);
        MethodNode h2 = reqMethod(cn, "handleCellGridClick", "(DDI)Z");
        requireEq("AdvancedCodingPanel.handleCellGridClick", replaceAllButtonIfne(h2, 5, 1, false), 1);
    }

    // 24. DrivePanel
    private static void patchDrivePanel(ClassNode cn) {
        MethodNode mc = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("DrivePanel.mouseClicked pair", replaceAllButtonPairs(mc, 7, false), 1);
        requireEq("DrivePanel.mouseClicked 1->3", replaceAllButtonCmpConst(mc, 7, 1, 3, Opcodes.IF_ICMPNE, false), 2);
        requireEq("DrivePanel.mouseClicked 0->1", replaceAllButtonIfne(mc, 7, 1, false), 2);
        MethodNode cd = reqMethod(cn, "clickDrawer", "(DDI)V");
        requireEq("DrivePanel.clickDrawer 1->3", replaceAllButtonCmpConst(cd, 5, 1, 3, Opcodes.IF_ICMPNE, false), 2);
        requireEq("DrivePanel.clickDrawer 0->1", replaceAllButtonIfne(cd, 5, 1, false), 1);
        MethodNode md = reqMethod(cn, "mouseDragged", "(L" + MBE + ";DD)Z");
        requireEq("DrivePanel.mouseDragged", replaceAllButtonIfne(md, 10, 1, false), 1);
    }

    // 25. WirelessComprehensiveWorkTerminalScreen
    private static void patchWcwtScreen(ClassNode cn) {
        MethodNode mc = reqMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z");
        requireEq("WCWT.mouseClicked pairs", replaceAllButtonPairs(mc, 7, false), 2);
        requireEq("WCWT.mouseClicked 1->3", replaceAllButtonCmpConst(mc, 7, 1, 3, Opcodes.IF_ICMPNE, false), 1);
        requireEq("WCWT.mouseClicked 0->1", replaceAllButtonIfne(mc, 7, 1, false), 8);
        int remapped = 0;
        for (AbstractInsnNode n = mc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, cn.name, "dispatchManualWorkspaceResultClick", "(Lnet/minecraft/world/inventory/Slot;I)V")) {
                AbstractInsnNode p = prevReal(n);
                if (isVarLoad(p, 7)) {
                    mc.instructions.insert(p, new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "sdlToContainerButton", "(I)I", false));
                    remapped++;
                }
            }
        }
        requireEq("WCWT.mouseClicked remap dispatchManualWorkspaceResultClick", remapped, 1);

        MethodNode ht = reqMethod(cn, "handleToolkitMemoryClick", "(DDI)Z");
        requireEq("WCWT.handleToolkitMemoryClick pair", replaceAllButtonPairs(ht, 5, false), 1);
        requireEq("WCWT.handleToolkitMemoryClick 0->1", replaceAllButtonIfne(ht, 5, 1, false), 3);
    }

    // 26. WcwtWirelessFeatures
    private static void guardDebugMagnetCalls(ClassNode cn, MethodNode mn, String[] expectedSubs, Object[][] framesAtAfter) {
        int found = 0;
        List<AbstractInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, cn.name, "debugMagnet", "(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/String;[Ljava/lang/Object;)V")) {
                calls.add(n);
            }
        }
        if (calls.size() != expectedSubs.length) {
            throw new IllegalStateException(mn.name + ": expected " + expectedSubs.length + " debugMagnet calls, found " + calls.size());
        }
        for (int i = 0; i < calls.size(); i++) {
            AbstractInsnNode call = calls.get(i);
            AbstractInsnNode start = call;
            while (start != null) {
                if (start instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains(expectedSubs[i])) {
                    start = prevReal(start); // aload player
                    break;
                }
                start = start.getPrevious();
            }
            if (start == null) {
                throw new IllegalStateException(mn.name + ": could not find ldc containing '" + expectedSubs[i] + "'");
            }
            LabelNode afterLbl = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DEBUG_MAGNET", "Z"));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, afterLbl));
            mn.instructions.insertBefore(start, guard);

            InsnList after = new InsnList();
            after.add(afterLbl);
            after.add(new FrameNode(Opcodes.F_NEW, framesAtAfter[i].length, framesAtAfter[i], 0, new Object[]{}));
            mn.instructions.insert(call, after);
            found++;
        }
        requireEq(mn.name + " guardDebugMagnetCalls", found, expectedSubs.length);
    }

    private static void patchWcwtFeatures(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_EMPTY_RESTOCK", "Ljava/util/HashMap;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_EMPTY_TAG", "Lnet/minecraft/nbt/CompoundTag;", null, null));

        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("WcwtWirelessFeatures.<clinit> RETURN not found");
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new InsnNode(Opcodes.ICONST_0));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_EMPTY_RESTOCK", "Ljava/util/HashMap;"));
        init.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_EMPTY_TAG", "Lnet/minecraft/nbt/CompoundTag;"));
        clinit.instructions.insertBefore(ret, init);

        String sp = "net/minecraft/server/level/ServerPlayer";
        String tt = "com/lhy/wcwt/helpers/WcwtWirelessFeatures$TerminalTarget";
        String st = "net/minecraft/world/item/ItemStack";
        String ie = "net/minecraft/world/entity/item/ItemEntity";
        String pl = "net/minecraft/world/entity/player/Player";
        String ig = "appeng/api/networking/IGrid";
        String ip = "appeng/util/prioritylist/IPartitionList";
        String inc = "appeng/api/config/IncludeExclude";
        String ak = "appeng/api/stacks/AEItemKey";

        // tickMagnet
        MethodNode tm = reqMethod(cn, "tickMagnet", "(L" + sp + ";L" + tt + ";)V");
        guardDebugMagnetCalls(cn, tm,
                new String[]{"magnet pull skipped", "magnet pull scan", "magnet pull candidate"},
                new Object[][]{
                        new Object[]{sp, tt, st, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ig, ip, inc},
                        new Object[]{sp, tt, st, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ig, ip, inc, "java/util/List"},
                        new Object[]{sp, tt, st, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ig, ip, inc, "java/util/List", "java/util/Iterator", ie, st, ak, Opcodes.INTEGER, Opcodes.INTEGER},
                });

        // canInsertPickup
        MethodNode ci = reqMethod(cn, "canInsertPickup", "(L" + st + ";L" + st + ";L" + sp + ";)Z");
        guardDebugMagnetCalls(cn, ci,
                new String[]{"eligible by restock", "ineligible: stack=", "empty whitelist", "filter check:"},
                new Object[][]{
                        new Object[]{st, st, sp},
                        new Object[]{st, st, sp, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                        new Object[]{st, st, sp, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ip, inc},
                        new Object[]{st, st, sp, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ip, inc, ak, Opcodes.INTEGER},
                });

        // findTerminalTarget
        MethodNode ft = reqMethod(cn, "findTerminalTarget", "(L" + sp + ";Ljava/util/function/Predicate;)L" + tt + ";");
        guardDebugMagnetCalls(cn, ft,
                new String[]{"found in curios", "found in inventory", "not found"},
                new Object[][]{
                        new Object[]{sp, "java/util/function/Predicate", "java/util/Iterator", "com/lhy/wcwt/compat/CuriosBridge$CurioSlotSpec", st},
                        new Object[]{sp, "java/util/function/Predicate", "net/minecraft/world/entity/player/Inventory", Opcodes.INTEGER, st},
                        new Object[]{sp, "java/util/function/Predicate", "net/minecraft/world/entity/player/Inventory", tt},
                });

        // syncRestockAmounts: reuse OALGO_EMPTY_RESTOCK
        MethodNode sr = reqMethod(cn, "syncRestockAmounts", "(L" + sp + ";L" + tt + ";)V");
        int maps = 0;
        for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                AbstractInsnNode d = nextReal(n);
                AbstractInsnNode inv = nextReal(d);
                if (d != null && d.getOpcode() == Opcodes.DUP && isCall(inv, Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V")) {
                    next = inv.getNext();
                    sr.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_EMPTY_RESTOCK", "Ljava/util/HashMap;"));
                    sr.instructions.remove(d);
                    sr.instructions.remove(inv);
                    maps++;
                }
            }
            n = next;
        }
        requireEq("WcwtWirelessFeatures.syncRestockAmounts EMPTY_RESTOCK", maps, 2);

        // createFilter: reuse OALGO_EMPTY_TAG
        MethodNode cf = reqMethod(cn, "createFilter", "(L" + st + ";Lnet/minecraft/core/component/DataComponentType;L" + pl + ";)L" + ip + ";");
        int tags = 0;
        for (AbstractInsnNode n = cf.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("net/minecraft/nbt/CompoundTag")) {
                AbstractInsnNode d = nextReal(n);
                AbstractInsnNode inv = nextReal(d);
                if (d != null && d.getOpcode() == Opcodes.DUP && isCall(inv, Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V")) {
                    next = inv.getNext();
                    cf.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_EMPTY_TAG", "Lnet/minecraft/nbt/CompoundTag;"));
                    cf.instructions.remove(d);
                    cf.instructions.remove(inv);
                    tags++;
                }
            }
            n = next;
        }
        requireEq("WcwtWirelessFeatures.createFilter EMPTY_TAG", tags, 1);

        // insertPickupIntoME: null-check AEItemKey.of(stack) + guard debugMagnet
        MethodNode ins = reqMethod(cn, "insertPickupIntoME", "(L" + ie + ";L" + pl + ";)Z");
        AbstractInsnNode ofCall = null;
        for (AbstractInsnNode n = ins.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, ak, "of", "(L" + st + ";)L" + ak + ";")) {
                ofCall = n;
                break;
            }
        }
        if (ofCall == null) throw new IllegalStateException("insertPickupIntoME AEItemKey.of not found");
        AbstractInsnNode aloadStack = prevReal(ofCall);
        AbstractInsnNode getInv = prevReal(aloadStack);
        AbstractInsnNode getStor = prevReal(getInv);
        AbstractInsnNode aloadGrid = prevReal(getStor);
        LabelNode lKeyOk = new LabelNode();
        InsnList keyCheck = new InsnList();
        keyCheck.add(new VarInsnNode(Opcodes.ALOAD, 3));
        keyCheck.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ak, "of", "(L" + st + ";)L" + ak + ";", false));
        keyCheck.add(new VarInsnNode(Opcodes.ASTORE, 8));
        keyCheck.add(new VarInsnNode(Opcodes.ALOAD, 8));
        keyCheck.add(new JumpInsnNode(Opcodes.IFNONNULL, lKeyOk));
        keyCheck.add(new InsnNode(Opcodes.ICONST_0));
        keyCheck.add(new InsnNode(Opcodes.IRETURN));
        keyCheck.add(lKeyOk);
        keyCheck.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{ie, pl, sp, st, tt, ig, Opcodes.TOP, Opcodes.TOP, ak}, 0, new Object[]{}));
        ins.instructions.insertBefore(aloadGrid, keyCheck);
        ins.instructions.remove(aloadStack);
        ins.instructions.set(ofCall, new VarInsnNode(Opcodes.ALOAD, 8));

        guardDebugMagnetCalls(cn, ins,
                new String[]{"entity stack empty", "no eligible terminal", "grid/storage missing", "insert failed", "inserted:"},
                new Object[][]{
                        new Object[]{ie, pl, sp, st},
                        new Object[]{ie, pl, sp, st, tt},
                        new Object[]{ie, pl, sp, st, tt, ig},
                        new Object[]{ie, pl, sp, st, tt, ig, Opcodes.LONG},
                        new Object[]{ie, pl, sp, st, tt, ig, Opcodes.LONG},
                });
    }
}
"""


def _compile_all(td: Path, asm_jars: list[str]) -> tuple[dict[str, bytes], Path]:
    javac = find_java_tool("javac")
    stubs_dir = td / "stubs"
    helpers_dir = td / "helpers"
    stubs_out = td / "stubs_out"
    helpers_out = td / "helpers_out"
    patcher_dir = td / "patcher"
    for d in (stubs_dir, helpers_dir, stubs_out, helpers_out, patcher_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_srcs: list[str] = []
    for rel, src in STUB_FILES.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        stub_srcs.append(str(p))
    subprocess.run([javac, "--release", "25", "-g:none", "-d", str(stubs_out), *stub_srcs], check=True)

    helper_srcs: list[str] = []
    for rel, src in HELPER_FILES.items():
        p = helpers_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        helper_srcs.append(str(p))
    subprocess.run(
        [javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helpers_out), *helper_srcs],
        check=True,
    )

    helper_bytes: dict[str, bytes] = {}
    for cls_file in sorted(helpers_out.rglob("*.class")):
        rel_name = cls_file.relative_to(helpers_out).as_posix()
        helper_bytes[rel_name] = cls_file.read_bytes()

    patcher_src = patcher_dir / "Ae2SuiteAuditPatcher.java"
    patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    subprocess.run([javac, "--release", "25", "-cp", cp, "-d", str(patcher_dir), str(patcher_src)], check=True)
    return helper_bytes, patcher_dir


def _inspect_jar(jar_path: Path) -> tuple[bool, bool, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    missing = [c for c in TARGET_CLASSES if c not in names]
    if missing:
        return False, False, missing
    already = all(h in names for h in HELPER_ENTRIES)
    return True, already, []


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def _apply_jar(jar_path: Path) -> None:
    asm_jars = find_asm_paths()
    java_bin = find_java_tool("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_bytes, patcher_dir = _compile_all(td, asm_jars)
        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin:
                for entry in TARGET_CLASSES:
                    dst = in_dir / entry
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zin.read(entry))

                cp = os.pathsep.join([str(patcher_dir), *asm_jars])
                subprocess.run([java_bin, "-cp", cp, "Ae2SuiteAuditPatcher", str(in_dir), str(out_dir)], check=True)

                patched_bytes: dict[str, bytes] = {}
                for entry in TARGET_CLASSES:
                    patched_bytes[entry] = (out_dir / entry).read_bytes()

                written: set[str] = set()
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for info in zin.infolist():
                        fn = info.filename
                        if fn in written:
                            raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                        new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                        if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                            new_info.compress_type = zipfile.ZIP_STORED
                        elif info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                            new_info.compress_type = zipfile.ZIP_STORED
                        else:
                            new_info.compress_type = zipfile.ZIP_DEFLATED
                        new_info.external_attr = info.external_attr
                        new_info.internal_attr = info.internal_attr
                        new_info.create_system = info.create_system
                        new_info.comment = info.comment
                        new_info.extra = info.extra
                        if fn in patched_bytes:
                            zout.writestr(new_info, patched_bytes[fn])
                        elif fn in helper_bytes:
                            zout.writestr(new_info, helper_bytes[fn])
                        else:
                            zout.writestr(new_info, zin.read(fn))
                        written.add(fn)
                    for fn in sorted(helper_bytes.keys()):
                        if fn in written:
                            continue
                        new_info = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                        new_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(new_info, helper_bytes[fn])
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        except BaseException:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
            raise


def _run_self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        c1 = td / "copy1.jar"
        c2 = td / "copy2.jar"
        neg = td / "neg.jar"
        shutil.copy2(src_jar, c1)
        shutil.copy2(src_jar, c2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        is_t, already, missing = _inspect_jar(c1)
        if not is_t or already:
            print(f"SELF_TEST_FAIL: source jar must be unpatched AE2-Suite (is_t={is_t}, already={already}, missing={missing})", file=sys.stderr)
            return 2

        _apply_jar(c1)
        sha1 = sha256_file(c1)
        verify_zip_integrity(c1)
        bad_jij = _check_jij(c1)
        _, after_ok, _ = _inspect_jar(c1)

        # Idempotency check (via CLI subprocess so NOOP path is exercised end-to-end)
        r_idem = subprocess.run([sys.executable, __file__, "--apply", str(c1)], capture_output=True, text=True)
        sha1b = sha256_file(c1)
        r_chk = subprocess.run([sys.executable, __file__, "--check", str(c1)], capture_output=True, text=True)
        idem = (r_idem.returncode == 0) and (sha1 == sha1b) and after_ok and (r_chk.returncode == 0)

        # Determinism check
        _apply_jar(c2)
        sha2 = sha256_file(c2)
        det = (sha1 == sha2)

        # Negative test (both --check and --apply must fail non-zero on non-target JAR)
        r_neg_c = subprocess.run([sys.executable, __file__, "--check", str(neg)], capture_output=True, text=True)
        r_neg_a = subprocess.run([sys.executable, __file__, "--apply", str(neg)], capture_output=True, text=True)
        neg_ok = (r_neg_c.returncode != 0) and (r_neg_a.returncode != 0)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))

        print(f"SELF_TEST: IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} dups={dups} sha={sha1}")
        if not (idem and det and neg_ok and tz is None and bad_jij == 0 and dups == 0):
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Deep audit & optimization patcher for AE2-Suite-26.4.jar")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return _run_self_test(jar_path)

    is_target, already, missing = _inspect_jar(jar_path)
    if not is_target:
        print(f"ERROR: Not target AE2-Suite-26.4.jar (missing {len(missing)} classes, first={missing[:3]}): {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    _apply_jar(jar_path)
    print(f"PATCHED: {jar_path.name} (SHA256={sha256_file(jar_path)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
