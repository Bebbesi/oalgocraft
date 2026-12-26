package com.oalgocraft.client.crafting;

import com.mojang.logging.LogUtils;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import org.slf4j.Logger;

/**
 * Zero-compile-dependency cached {@link MethodHandle} bridge to
 * {@code com.oalgocraft.core.crafting.CraftingConflictClientState}.
 *
 * <p>Keeps {@code oalgocraft-client} 100% standalone in CI while cleanly binding
 * to {@code oalgocraft-core} at runtime when both mods are installed.
 */
public final class CraftingConflictBridge {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final String TARGET_CLASS = "com.oalgocraft.core.crafting.CraftingConflictClientState";

    private static volatile boolean resolved;
    private static volatile Handles handles;
    private static volatile Backend testBackend;

    private CraftingConflictBridge() {}

    public interface Backend {
        boolean hasConflict(int containerId);

        int selectedIndex(int containerId);

        int totalCount(int containerId);

        String recipeId(int containerId);

        String outputLabel(int containerId);

        String modName(int containerId);

        void requestCycle(int containerId, int delta);
    }

    private record Handles(
            MethodHandle hasConflict,
            MethodHandle selectedIndex,
            MethodHandle totalCount,
            MethodHandle recipeId,
            MethodHandle outputLabel,
            MethodHandle modName,
            MethodHandle requestCycle) {}

    public static boolean isAvailable() {
        return testBackend != null || resolve() != null;
    }

    public static boolean hasConflict(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return mock.hasConflict(containerId);
        }
        Handles h = resolve();
        if (h == null) {
            return false;
        }
        try {
            return (boolean) h.hasConflict().invokeExact(containerId);
        } catch (Throwable t) {
            return false;
        }
    }

    public static int selectedIndex(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return mock.selectedIndex(containerId);
        }
        Handles h = resolve();
        if (h == null) {
            return 0;
        }
        try {
            return (int) h.selectedIndex().invokeExact(containerId);
        } catch (Throwable t) {
            return 0;
        }
    }

    public static int totalCount(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return mock.totalCount(containerId);
        }
        Handles h = resolve();
        if (h == null) {
            return 0;
        }
        try {
            return (int) h.totalCount().invokeExact(containerId);
        } catch (Throwable t) {
            return 0;
        }
    }

    public static String recipeId(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return safe(mock.recipeId(containerId));
        }
        Handles h = resolve();
        if (h == null) {
            return "";
        }
        try {
            return safe((String) h.recipeId().invokeExact(containerId));
        } catch (Throwable t) {
            return "";
        }
    }

    public static String outputLabel(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return safe(mock.outputLabel(containerId));
        }
        Handles h = resolve();
        if (h == null) {
            return "";
        }
        try {
            return safe((String) h.outputLabel().invokeExact(containerId));
        } catch (Throwable t) {
            return "";
        }
    }

    public static String modName(int containerId) {
        Backend mock = testBackend;
        if (mock != null) {
            return safe(mock.modName(containerId));
        }
        Handles h = resolve();
        if (h == null) {
            return "";
        }
        try {
            return safe((String) h.modName().invokeExact(containerId));
        } catch (Throwable t) {
            return "";
        }
    }

    public static void requestCycle(int containerId, int delta) {
        if (delta == 0) {
            return;
        }
        Backend mock = testBackend;
        if (mock != null) {
            mock.requestCycle(containerId, delta);
            return;
        }
        Handles h = resolve();
        if (h == null) {
            return;
        }
        try {
            h.requestCycle().invokeExact(containerId, delta);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft_client] Failed to cycle crafting recipe for container {}: {}",
                    containerId, t.toString());
        }
    }

    static void setTestBackend(Backend backend) {
        testBackend = backend;
    }

    static void clearTestBackend() {
        testBackend = null;
    }

    private static String safe(String value) {
        return value != null ? value : "";
    }

    private static Handles resolve() {
        if (resolved) {
            return handles;
        }
        synchronized (CraftingConflictBridge.class) {
            if (resolved) {
                return handles;
            }
            try {
                Class<?> cls = Class.forName(TARGET_CLASS, false, CraftingConflictBridge.class.getClassLoader());
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                MethodHandle hasConflict = lookup.findStatic(
                        cls, "hasConflict", MethodType.methodType(boolean.class, int.class));
                MethodHandle selectedIndex = lookup.findStatic(
                        cls, "selectedIndex", MethodType.methodType(int.class, int.class));
                MethodHandle totalCount = lookup.findStatic(
                        cls, "totalCount", MethodType.methodType(int.class, int.class));
                MethodHandle recipeId = lookup.findStatic(
                        cls, "recipeId", MethodType.methodType(String.class, int.class));
                MethodHandle outputLabel = lookup.findStatic(
                        cls, "outputLabel", MethodType.methodType(String.class, int.class));
                MethodHandle modName = lookup.findStatic(
                        cls, "modName", MethodType.methodType(String.class, int.class));
                MethodHandle requestCycle = lookup.findStatic(
                        cls, "requestCycle", MethodType.methodType(void.class, int.class, int.class));
                handles = new Handles(
                        hasConflict, selectedIndex, totalCount, recipeId, outputLabel, modName, requestCycle);
            } catch (ClassNotFoundException ignored) {
                handles = null;
            } catch (Throwable t) {
                LOGGER.warn("[oalgocraft_client] Unable to bind {}: {}", TARGET_CLASS, t.toString());
                handles = null;
            } finally {
                resolved = true;
            }
            return handles;
        }
    }
}
