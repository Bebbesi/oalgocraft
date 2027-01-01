package com.oalgocraft.client.crafting;

import com.mojang.logging.LogUtils;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Method;
import java.util.LinkedHashSet;
import java.util.Set;
import net.neoforged.fml.ModList;
import org.slf4j.Logger;

/**
 * Zero-compile-dependency cached {@link MethodHandle} bridge to
 * {@code com.oalgocraft.core.crafting.CraftingConflictClientState}.
 *
 * <p>Keeps {@code oalgocraft-client} 100% standalone in CI while cleanly binding
 * to {@code oalgocraft-core} at runtime across NeoForge 26.4 JPMS module/classloader
 * boundaries when both mods are installed.
 */
public final class CraftingConflictBridge {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final String CORE_MOD_ID = "oalgocraft";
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

    static void resetResolutionForTest() {
        synchronized (CraftingConflictBridge.class) {
            handles = null;
            resolved = false;
        }
    }

    static boolean bindClassForTest(Class<?> targetClass) {
        synchronized (CraftingConflictBridge.class) {
            try {
                handles = bindTargetClass(targetClass);
                resolved = true;
                return handles != null;
            } catch (Throwable t) {
                handles = null;
                resolved = true;
                return false;
            }
        }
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
                Class<?> cls = loadTargetClass();
                if (cls != null) {
                    handles = bindTargetClass(cls);
                    LOGGER.info("[oalgocraft_client] Bound crafting conflict bridge to {} (loader={})",
                            TARGET_CLASS, cls.getClassLoader());
                } else {
                    handles = null;
                    if (isCoreModLoadedSafe()) {
                        LOGGER.warn("[oalgocraft_client] Mod '{}' is loaded but {} could not be resolved; "
                                + "crafting conflict cycler UI will be inactive", CORE_MOD_ID, TARGET_CLASS);
                    }
                }
            } catch (Throwable t) {
                LOGGER.warn("[oalgocraft_client] Unable to bind {}: {}", TARGET_CLASS, t.toString());
                handles = null;
            } finally {
                resolved = true;
            }
            return handles;
        }
    }

    private static Class<?> loadTargetClass() {
        Set<ClassLoader> candidates = new LinkedHashSet<>();
        ClassLoader ownLoader = CraftingConflictBridge.class.getClassLoader();
        if (ownLoader != null) {
            candidates.add(ownLoader);
        }
        ClassLoader tccl = Thread.currentThread().getContextClassLoader();
        if (tccl != null) {
            candidates.add(tccl);
        }
        ModuleLayer layer = CraftingConflictBridge.class.getModule().getLayer();
        if (layer != null) {
            for (Module module : layer.modules()) {
                ClassLoader cl = module.getClassLoader();
                if (cl != null) {
                    candidates.add(cl);
                }
            }
        }

        for (ClassLoader cl : candidates) {
            try {
                return Class.forName(TARGET_CLASS, false, cl);
            } catch (ClassNotFoundException | LinkageError ignored) {
                // Try next classloader candidate.
            }
        }
        try {
            return Class.forName(TARGET_CLASS);
        } catch (ClassNotFoundException | LinkageError ignored) {
            return null;
        }
    }

    private static Handles bindTargetClass(Class<?> cls) throws ReflectiveOperationException {
        MethodHandle hasConflict = findStaticMethod(cls, "hasConflict", boolean.class, int.class);
        MethodHandle selectedIndex = findStaticMethod(cls, "selectedIndex", int.class, int.class);
        MethodHandle totalCount = findStaticMethod(cls, "totalCount", int.class, int.class);
        MethodHandle recipeId = findStaticMethod(cls, "recipeId", String.class, int.class);
        MethodHandle outputLabel = findStaticMethod(cls, "outputLabel", String.class, int.class);
        MethodHandle modName = findStaticMethod(cls, "modName", String.class, int.class);
        MethodHandle requestCycle = findStaticMethod(cls, "requestCycle", void.class, int.class, int.class);
        return new Handles(
                hasConflict, selectedIndex, totalCount, recipeId, outputLabel, modName, requestCycle);
    }

    private static MethodHandle findStaticMethod(
            Class<?> cls, String name, Class<?> returnType, Class<?>... parameterTypes)
            throws ReflectiveOperationException {
        MethodType type = MethodType.methodType(returnType, parameterTypes);
        try {
            return MethodHandles.publicLookup().findStatic(cls, name, type);
        } catch (IllegalAccessException jpmsFallback) {
            Method method = cls.getMethod(name, parameterTypes);
            method.trySetAccessible();
            return MethodHandles.lookup().unreflect(method).asType(type);
        }
    }

    private static boolean isCoreModLoadedSafe() {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded(CORE_MOD_ID);
        } catch (Throwable ignored) {
            return false;
        }
    }
}
