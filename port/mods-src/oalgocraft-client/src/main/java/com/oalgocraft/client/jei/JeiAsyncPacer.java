package com.oalgocraft.client.jei;

import com.oalgocraft.client.util.PotatoMode;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Lowers {@code JEI-AsyncStart} worker thread priority to {@link Thread#MIN_PRIORITY},
 * aborts plugin callbacks immediately on client disconnect / cancellation (all core counts),
 * and paces heavy plugin indexing callbacks on low-core PCs (&lt;= 4 logical cores) so
 * world-join chunk meshing and the integrated server thread are never starved.
 */
public final class JeiAsyncPacer {
    private static final Logger LOGGER = LoggerFactory.getLogger(JeiAsyncPacer.class);
    public static final String ASYNC_THREAD_NAME = "JEI-AsyncStart";
    private static final String OALGO_JEI_ASYNC_START_CLASS = "mezz.jei.library.startup.OalgoJeiAsyncStart";
    private static final int DEFAULT_PACE_CORES = 4;
    private static final long DEFAULT_PACE_MS = 25L;
    private static final long DEFAULT_SLOW_PLUGIN_MS = 50L;
    private static volatile BooleanSupplier worldActiveSupplier = JeiAsyncPacer::isClientWorldActive;
    private static volatile Runnable cancelHook = JeiAsyncPacer::cancelJeiAsyncStartReflective;
    private static volatile BooleanSupplier externalAbortedSupplier = JeiAsyncPacer::isJeiAsyncStartAbortedReflective;
    private static final TargetHandles EMPTY_HANDLES = new TargetHandles(null, null, null);
    private static volatile TargetHandles cachedAsyncStartHandles;

    private static final ClassValue<TargetHandles> TARGET_HANDLES = new ClassValue<>() {
        @Override
        protected TargetHandles computeValue(Class<?> cls) {
            MethodHandles.Lookup publicLookup = MethodHandles.publicLookup();
            MethodHandle cancel = null;
            MethodHandle isAborted = null;
            VarHandle cancelledField = null;
            try {
                Method m = cls.getMethod("cancel");
                cancel = publicLookup.unreflect(m).asType(MethodType.methodType(void.class));
            } catch (Throwable ignored) {
            }
            try {
                Method m = cls.getMethod("isAborted");
                isAborted = publicLookup.unreflect(m).asType(MethodType.methodType(boolean.class));
            } catch (Throwable ignored) {
            }
            try {
                Field f = cls.getField("CANCELLED");
                if (f.getType() == boolean.class) {
                    cancelledField = publicLookup.unreflectVarHandle(f);
                }
            } catch (Throwable ignored) {
            }
            return new TargetHandles(cancel, isAborted, cancelledField);
        }
    };

    private record TargetHandles(MethodHandle cancel, MethodHandle isAborted, VarHandle cancelledField) {}

    private JeiAsyncPacer() {}

    static void setWorldActiveSupplierForTest(BooleanSupplier supplier) {
        worldActiveSupplier = supplier != null ? supplier : JeiAsyncPacer::isClientWorldActive;
    }

    static void setCancelHookForTest(Runnable hook) {
        cancelHook = hook != null ? hook : JeiAsyncPacer::cancelJeiAsyncStartReflective;
    }

    static void setExternalAbortedSupplierForTest(BooleanSupplier supplier) {
        externalAbortedSupplier = supplier != null ? supplier : JeiAsyncPacer::isJeiAsyncStartAbortedReflective;
    }

    /**
     * Signals {@code JEI-AsyncStart} cancellation immediately (e.g. from {@code Minecraft.disconnect} HEAD),
     * before {@code mc.level}, {@code mc.player}, or {@code mc.getConnection()} are cleared.
     */
    public static void cancelAsyncStart() {
        try {
            cancelHook.run();
        } catch (Throwable t) {
            LOGGER.debug("[OalgoCraft] Failed to signal {} cancellation: {}", ASYNC_THREAD_NAME, t.toString());
        }
    }

    static boolean isWorldActive() {
        return worldActiveSupplier.getAsBoolean();
    }

    static boolean isCancelledOrDisconnected() {
        if (externalAbortedSupplier.getAsBoolean()) {
            return true;
        }
        return !isWorldActive();
    }

    /**
     * Returns {@code true} when background {@code JEI-AsyncStart} work should abort mid-plugin
     * (e.g. inside {@code AnvilRecipeMaker.getBookEnchantmentRecipes}) because disconnect/cancellation
     * started after the plugin callback had already begun.
     */
    public static boolean shouldAbortAsyncWork() {
        return isAsyncJeiThread(Thread.currentThread()) && isCancelledOrDisconnected();
    }

    private static TargetHandles resolveAsyncStartHandles() {
        TargetHandles cached = cachedAsyncStartHandles;
        if (cached != null) {
            return cached;
        }
        TargetHandles resolved;
        try {
            Class<?> cls = Class.forName(OALGO_JEI_ASYNC_START_CLASS);
            resolved = TARGET_HANDLES.get(cls);
        } catch (ClassNotFoundException ignored) {
            resolved = EMPTY_HANDLES;
        } catch (LinkageError t) {
            LOGGER.debug("[OalgoCraft] Could not resolve {}: {}", OALGO_JEI_ASYNC_START_CLASS, t.toString());
            resolved = EMPTY_HANDLES;
        }
        cachedAsyncStartHandles = resolved;
        return resolved;
    }

    private static void cancelJeiAsyncStartReflective() {
        if (cancelWithHandles(resolveAsyncStartHandles(), "OalgoJeiAsyncStart")) {
            LOGGER.debug("[OalgoCraft] Signalled {}.cancel() on disconnect", ASYNC_THREAD_NAME);
        }
    }

    static boolean cancelTarget(Class<?> asyncStartClass) {
        if (asyncStartClass == null) {
            return false;
        }
        return cancelWithHandles(TARGET_HANDLES.get(asyncStartClass), asyncStartClass.getSimpleName());
    }

    private static boolean cancelWithHandles(TargetHandles h, String targetName) {
        if (h == null || h == EMPTY_HANDLES) {
            return false;
        }
        if (h.cancel() != null) {
            try {
                h.cancel().invokeExact();
                return true;
            } catch (Throwable t) {
                LOGGER.debug("[OalgoCraft] Failed invoking {}.cancel(): {}", targetName, t.toString());
                return false;
            }
        }
        if (h.cancelledField() != null) {
            try {
                h.cancelledField().set(true);
                return true;
            } catch (Throwable t) {
                LOGGER.debug("[OalgoCraft] Failed setting {}.CANCELLED: {}", targetName, t.toString());
                return false;
            }
        }
        return false;
    }

    private static boolean isJeiAsyncStartAbortedReflective() {
        return isAbortedWithHandles(resolveAsyncStartHandles());
    }

    static boolean isTargetAborted(Class<?> asyncStartClass) {
        if (asyncStartClass == null) {
            return false;
        }
        return isAbortedWithHandles(TARGET_HANDLES.get(asyncStartClass));
    }

    private static boolean isAbortedWithHandles(TargetHandles h) {
        if (h == null || h == EMPTY_HANDLES) {
            return false;
        }
        if (h.cancelledField() != null) {
            try {
                if ((boolean) h.cancelledField().get()) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
        }
        if (h.isAborted() != null) {
            try {
                return (boolean) h.isAborted().invokeExact();
            } catch (Throwable ignored) {
                return false;
            }
        }
        return false;
    }

    private static boolean isClientWorldActive() {
        try {
            net.minecraft.client.Minecraft mc = net.minecraft.client.Minecraft.getInstance();
            return mc != null && mc.level != null && mc.player != null && mc.getConnection() != null;
        } catch (LinkageError ignored) {
            return true;
        }
    }

    public static boolean isAsyncJeiThread(Thread thread) {
        return thread != null && ASYNC_THREAD_NAME.equals(thread.getName());
    }

    public static int targetAsyncPriority(int availableProcessors, int paceCoreThreshold) {
        if (shouldPace(availableProcessors, paceCoreThreshold, true)) {
            return Thread.MIN_PRIORITY;
        }
        return Math.max(Thread.MIN_PRIORITY, Thread.NORM_PRIORITY - 1);
    }

    public static void lowerCurrentThreadPriorityIfAsync() {
        Thread cur = Thread.currentThread();
        if (!isAsyncJeiThread(cur)) {
            return;
        }
        int target = targetAsyncPriority(Runtime.getRuntime().availableProcessors(), configuredPaceCores());
        if (cur.getPriority() != target) {
            cur.setPriority(target);
            LOGGER.info("[OalgoCraft] Set {} worker thread priority to {} (cores={}, paceCores={})",
                    cur.getName(), target, Runtime.getRuntime().availableProcessors(), configuredPaceCores());
        }
    }

    public static boolean shouldPace(int availableProcessors, int paceCoreThreshold, boolean isAsyncThread) {
        return isAsyncThread && (PotatoMode.isEnabled() || (availableProcessors <= paceCoreThreshold && paceCoreThreshold > 0));
    }

    public static int configuredPaceCores() {
        return Integer.getInteger("oalgocraft.jei.paceCores", DEFAULT_PACE_CORES);
    }

    public static long configuredPaceMs() {
        return Math.max(0L, Long.getLong("oalgocraft.jei.paceMs", DEFAULT_PACE_MS));
    }

    public static long configuredSlowPluginMs() {
        return Math.max(0L, Long.getLong("oalgocraft.jei.slowPluginMs", DEFAULT_SLOW_PLUGIN_MS));
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    public static Consumer wrapPluginConsumer(String title, Consumer delegate) {
        if (delegate == null) {
            return null;
        }
        Thread cur = Thread.currentThread();
        if (!isAsyncJeiThread(cur)) {
            return delegate;
        }
        final Thread asyncOwner = cur;
        final boolean pace = shouldPace(Runtime.getRuntime().availableProcessors(), configuredPaceCores(), true);
        final long paceMs = pace ? configuredPaceMs() : 0L;
        final long slowThresholdNs = pace ? configuredSlowPluginMs() * 1_000_000L : 0L;
        return plugin -> {
            Thread running = Thread.currentThread();
            boolean onAsync = (running == asyncOwner) || isAsyncJeiThread(running);
            if (isCancelledOrDisconnected()) {
                LOGGER.debug("[OalgoCraft] Skipping {} plugin callback '{}' on {} after client disconnect or cancellation",
                        ASYNC_THREAD_NAME, title, running.getName());
                return;
            }
            long startNs = (pace && onAsync) ? System.nanoTime() : 0L;
            try {
                delegate.accept(plugin);
            } finally {
                if (pace && onAsync && !isCancelledOrDisconnected()) {
                    long elapsedNs = System.nanoTime() - startNs;
                    if (elapsedNs >= slowThresholdNs) {
                        paceOnce(paceMs);
                    } else {
                        Thread.yield();
                    }
                }
            }
        };
    }

    public static void paceBetweenPhasesIfAsync() {
        Thread cur = Thread.currentThread();
        if (shouldPace(Runtime.getRuntime().availableProcessors(), configuredPaceCores(), isAsyncJeiThread(cur))
                && !isCancelledOrDisconnected()) {
            paceOnce(configuredPaceMs());
        }
    }

    static void paceOnce(long paceMs) {
        Thread.yield();
        if (paceMs > 0L) {
            try {
                Thread.sleep(paceMs);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
    }
}
