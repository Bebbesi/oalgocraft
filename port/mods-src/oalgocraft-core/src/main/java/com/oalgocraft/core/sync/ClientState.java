package com.oalgocraft.core.sync;

import com.oalgocraft.core.OalgoCraft;

import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * The client's copy of the local player's Age. Lives in common code (no client-only imports) so that payload
 * handlers and shared lock checks can reference it on any dist. Listeners (tooltip/JEI refresh) run on the client
 * main thread.
 */
public final class ClientState {
    private static volatile int age = 1;
    private static volatile int creativeState; // 0 = no player, 1 = not creative, 2 = creative
    private static volatile boolean hoverNameMasked;
    private static final List<Runnable> LISTENERS = new CopyOnWriteArrayList<>();

    private ClientState() {
    }

    public static int age() {
        return age;
    }

    public static void setAge(int newAge) {
        int old = age;
        age = newAge;
        if (old != newAge) fireChanged();
    }

    public static void reset() {
        age = 1;
        creativeState = 0;
        hoverNameMasked = false;
    }

    /**
     * Records that {@code ItemStackHoverNameMixin} actually masked at least one locked stack's
     * hover name to {@code "???"} on the client render thread (for example during JEI startup
     * before {@code AgeSyncPacket} or Creative mode arrived).
     */
    public static void markHoverNameMasked() {
        hoverNameMasked = true;
    }

    /**
     * Atomically reads and clears whether any hover name was masked since the last reset/consume.
     */
    public static boolean consumeHoverNameMasked() {
        boolean masked = hoverNameMasked;
        hoverNameMasked = false;
        return masked;
    }

    /**
     * Tracks the local player's creative flag (null = no player). Creative players are Age-exempt, so a game-mode
     * flip must re-run the listeners like an age change; nothing else fires on /gamemode.
     */
    public static void setCreative(Boolean creative) {
        int now = creative == null ? 0 : creative ? 2 : 1;
        int old = creativeState;
        creativeState = now;
        if (old != 0 && now != 0 && old != now) fireChanged();
    }

    /**
     * Seeds the tracked creative flag when it has not yet been observed ({@code creativeState == 0}), without firing
     * listeners. Called from JEI's initial visibility pass so that if JEI filters items before the first
     * {@code ClientTickEvent.Post}, an immediate {@code Survival <-> Creative} packet still triggers
     * {@link #fireChanged()}.
     */
    public static void observeCreative(boolean creative) {
        if (creativeState == 0) {
            creativeState = creative ? 2 : 1;
        }
    }

    /** Called whenever the client's age, rules or exemption state changes. */
    public static void addListener(Runnable r) {
        LISTENERS.add(r);
    }

    public static void removeListener(Runnable r) {
        LISTENERS.remove(r);
    }

    public static void fireChanged() {
        for (Runnable r : LISTENERS) {
            try {
                r.run();
            } catch (Throwable t) {
                OalgoCraft.LOG.error("[oalgocraft] client age listener failed", t);
            }
        }
    }
}
