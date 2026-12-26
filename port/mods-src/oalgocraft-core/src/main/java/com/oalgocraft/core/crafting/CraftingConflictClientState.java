package com.oalgocraft.core.crafting;

import java.util.concurrent.ConcurrentHashMap;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;

/**
 * Client-side cache of the latest crafting recipe conflict state per {@code containerId}.
 * <p>
 * Lives in common code so payload registration and standalone client mods (via reflection) share
 * one stable public API without eagerly loading client-only network classes on dedicated servers.
 */
public final class CraftingConflictClientState {
    public record Entry(int selectedIndex, int totalCount, String recipeId, String outputLabel, String modName) {
        public Entry {
            recipeId = recipeId == null ? "" : recipeId;
            outputLabel = outputLabel == null ? "" : outputLabel;
            modName = modName == null ? "" : modName;
        }
    }

    private static final ConcurrentHashMap<Integer, Entry> ENTRIES = new ConcurrentHashMap<>();

    private CraftingConflictClientState() {
    }

    public static void update(
            int containerId,
            int selectedIndex,
            int totalCount,
            String recipeId,
            String outputLabel,
            String modName) {
        if (totalCount <= 1) {
            ENTRIES.remove(containerId);
            return;
        }
        int boundedIndex = Math.max(0, Math.min(totalCount - 1, selectedIndex));
        ENTRIES.put(containerId, new Entry(boundedIndex, totalCount, recipeId, outputLabel, modName));
    }

    public static boolean hasConflict(int containerId) {
        return totalCount(containerId) > 1;
    }

    public static int selectedIndex(int containerId) {
        Entry entry = ENTRIES.get(containerId);
        return entry == null ? 0 : entry.selectedIndex();
    }

    public static int totalCount(int containerId) {
        Entry entry = ENTRIES.get(containerId);
        return entry == null ? 0 : entry.totalCount();
    }

    public static String recipeId(int containerId) {
        Entry entry = ENTRIES.get(containerId);
        return entry == null ? "" : entry.recipeId();
    }

    public static String outputLabel(int containerId) {
        Entry entry = ENTRIES.get(containerId);
        return entry == null ? "" : entry.outputLabel();
    }

    public static String modName(int containerId) {
        Entry entry = ENTRIES.get(containerId);
        return entry == null ? "" : entry.modName();
    }

    public static void clear(int containerId) {
        ENTRIES.remove(containerId);
    }

    public static void clear() {
        ENTRIES.clear();
    }

    public static void requestCycle(int containerId, int delta) {
        if (delta == 0) {
            return;
        }
        ClientSender.send(containerId, delta);
    }

    /** Lazy holder so {@link ClientPacketDistributor} is never resolved on dedicated servers. */
    private static final class ClientSender {
        static void send(int containerId, int delta) {
            ClientPacketDistributor.sendToServer(new CycleCraftingRecipePayload(containerId, delta));
        }
    }
}
