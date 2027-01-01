package com.oalgocraft.core.invview;

import java.util.Iterator;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Concurrency guard preventing two administrators from simultaneously editing
 * the same player's inventory or ender chest.
 */
public final class InventoryLockManager {

    public enum ViewKind {
        INVENTORY,
        ENDER_CHEST,
        CURIOS,
        BACKPACK
    }

    public record LockKey(UUID targetId, ViewKind kind) {
    }

    private final ConcurrentHashMap<LockKey, UUID> locks = new ConcurrentHashMap<>();

    public static final InventoryLockManager INSTANCE = new InventoryLockManager();

    public InventoryLockManager() {
    }

    /**
     * Attempts to acquire an exclusive lock for {@code viewerId} on {@code (targetId, kind)}.
     * Re-entrant for the same viewer.
     */
    public boolean tryLock(UUID targetId, ViewKind kind, UUID viewerId) {
        if (targetId == null || kind == null || viewerId == null) {
            return false;
        }
        LockKey key = new LockKey(targetId, kind);
        UUID existing = locks.putIfAbsent(key, viewerId);
        return existing == null || existing.equals(viewerId);
    }

    public boolean isLockedByOther(UUID targetId, ViewKind kind, UUID viewerId) {
        if (targetId == null || kind == null) {
            return false;
        }
        UUID holder = locks.get(new LockKey(targetId, kind));
        return holder != null && !holder.equals(viewerId);
    }

    public UUID getHolder(UUID targetId, ViewKind kind) {
        if (targetId == null || kind == null) {
            return null;
        }
        return locks.get(new LockKey(targetId, kind));
    }

    public boolean release(UUID targetId, ViewKind kind, UUID viewerId) {
        if (targetId == null || kind == null || viewerId == null) {
            return false;
        }
        return locks.remove(new LockKey(targetId, kind), viewerId);
    }

    /**
     * Releases every lock currently held by {@code viewerId} (e.g. on disconnect).
     */
    public int releaseAllForViewer(UUID viewerId) {
        if (viewerId == null) {
            return 0;
        }
        int released = 0;
        Iterator<Map.Entry<LockKey, UUID>> it = locks.entrySet().iterator();
        while (it.hasNext()) {
            Map.Entry<LockKey, UUID> entry = it.next();
            if (viewerId.equals(entry.getValue()) && locks.remove(entry.getKey(), viewerId)) {
                released++;
            }
        }
        return released;
    }

    public void clearAll() {
        locks.clear();
    }
}
