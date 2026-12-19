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
