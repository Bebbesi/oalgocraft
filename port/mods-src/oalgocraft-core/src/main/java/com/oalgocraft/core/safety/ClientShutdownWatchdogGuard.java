package com.oalgocraft.core.safety;

import java.io.IOException;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.IntConsumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Prevents the post-main {@code ClientShutdownWatchdog} exit race in NeoForge 26.4 where
 * {@code FMLLoader.close()} closes {@code Module minecraft} while the 15-second
 * {@code Client shutdown watchdog} daemon thread is still sleeping.
 *
 * <p>Without preloading, when a lingering non-daemon thread keeps the JVM alive for 15 seconds
 * after {@code Main.main()} returns, the watchdog wakes up, tries to resolve
 * {@code net.minecraft.server.dedicated.ServerWatchdog} for the first time on the client, and dies
 * with {@code NoClassDefFoundError} ({@code IOException: Module minecraft has been closed}) before
 * executing {@code System.exit(-8)}.
 *
 * <p>This guard applies two layers:
 * <ol>
 *   <li>Eagerly preloads and initializes the watchdog crash-report classes from
 *       {@code MinecraftShutdownMixin} while module readers are still open.</li>
 *   <li>Wraps {@code ClientShutdownWatchdog}'s worker lambda so any remaining closed-module or
 *       post-shutdown failure logs live non-daemon threads concisely without uncaught
 *       {@code NoClassDefFoundError} spam and still honors {@code forceShutdown} ({@code -8}).</li>
 * </ol>
 *
 * <p>Kill-switch: {@code -Doalgocraft.client.shutdownWatchdogGuard=false}.
 */
public final class ClientShutdownWatchdogGuard {
    public static final int WATCHDOG_EXIT_CODE = -8;
    private static final int MAX_CAUSE_DEPTH = 16;
    private static final int MAX_REPORTED_THREADS = 16;

    private static final Logger LOGGER = LoggerFactory.getLogger(ClientShutdownWatchdogGuard.class);
    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.client.shutdownWatchdogGuard", "true"));
    private static final AtomicBoolean PRELOADED = new AtomicBoolean(false);

    static final String[] PRELOAD_CLASSES = {
            "com.mojang.blaze3d.platform.ClientShutdownWatchdog",
            "net.minecraft.server.dedicated.ServerWatchdog",
            "net.neoforged.neoforge.logging.ThreadInfoUtil",
            "net.neoforged.neoforge.logging.ThreadInfoUtil$1",
            "net.minecraft.CrashReport",
            "net.minecraft.CrashReportCategory",
            "net.minecraft.CrashReportCategory$Entry",
            "net.minecraft.CrashReportDetail",
            "net.minecraft.SystemReport",
            "net.minecraft.ReportType",
            "net.minecraft.util.NativeModuleLister",
            "net.minecraft.util.NativeModuleLister$NativeModuleInfo",
            "net.minecraft.util.NativeModuleLister$NativeModuleVersion",
            "net.minecraft.util.FileUtil",
            "net.neoforged.neoforge.logging.CrashReportExtender",
            "net.neoforged.fml.CrashReportCallables"
    };

    private ClientShutdownWatchdogGuard() {}

    public static boolean isEnabled() {
        return ENABLED;
    }

    /**
     * Eagerly loads and initializes watchdog crash-report classes once before {@code FMLLoader}
     * closes its module readers. Safe to call repeatedly from {@code Minecraft#stop} and
     * {@code Minecraft#close}.
     */
    public static int preloadForShutdown(ClassLoader classLoader) {
        if (!ENABLED || !PRELOADED.compareAndSet(false, true)) {
            return 0;
        }
        return preloadClasses(classLoader, PRELOAD_CLASSES);
    }

    static int preloadClasses(ClassLoader classLoader, String[] classNames) {
        ClassLoader effectiveLoader =
                classLoader != null ? classLoader : ClientShutdownWatchdogGuard.class.getClassLoader();
        int loaded = 0;
        for (int i = 0; i < classNames.length; i++) {
            String name = classNames[i];
            if (name == null || name.isEmpty()) {
                continue;
            }
            try {
                Class.forName(name, true, effectiveLoader);
                loaded++;
            } catch (Throwable ignored) {
                // Optional inner/environment-specific class; never disrupt client shutdown.
            }
        }
        return loaded;
    }

    /**
     * Returns {@code true} if {@code error} or its cause chain indicates a closed-module /
     * classloading failure after {@code FMLLoader.close()}.
     */
    public static boolean isClosedModuleFailure(Throwable error) {
        Throwable cur = error;
        for (int depth = 0; cur != null && depth < MAX_CAUSE_DEPTH; depth++) {
            if (cur instanceof NoClassDefFoundError) {
                return true;
            }
            if (cur instanceof IOException) {
                String msg = cur.getMessage();
                if (msg != null && msg.contains("has been closed")) {
                    return true;
                }
            }
            Throwable next = cur.getCause();
            if (next == cur) {
                break;
            }
            cur = next;
        }
        return false;
    }

    /**
     * Handles any throwable raised inside {@code ClientShutdownWatchdog}'s background thread
     * without referencing unloaded classes or allocating lambdas, then honors
     * {@code forceShutdown} with vanilla exit code {@value #WATCHDOG_EXIT_CODE}.
     */
    public static void handleWatchdogThrowable(
            String callsite, long mainThreadId, boolean forceShutdown, Throwable error) {
        handleWatchdogThrowable(callsite, mainThreadId, forceShutdown, error, System::exit);
    }

    static void handleWatchdogThrowable(
            String callsite,
            long mainThreadId,
            boolean forceShutdown,
            Throwable error,
            IntConsumer exitAction) {
        try {
            String safeCallsite = callsite != null ? callsite : "unknown";
            String liveThreads = formatLiveNonDaemonThreads(Thread.currentThread());
            String summary = summarizeThrowable(error);
            if (isClosedModuleFailure(error)) {
                LOGGER.warn(
                        "[oalgocraft] Client shutdown watchdog ({}, mainTid={}) hit closed module during shutdown ({}); live non-daemon threads: [{}]",
                        safeCallsite,
                        mainThreadId,
                        summary,
                        liveThreads);
            } else {
                LOGGER.warn(
                        "[oalgocraft] Client shutdown watchdog ({}, mainTid={}) failed during shutdown ({}); live non-daemon threads: [{}]",
                        safeCallsite,
                        mainThreadId,
                        summary,
                        liveThreads);
            }
        } catch (Throwable ignored) {
            // Logging backend may already be tearing down; proceed directly to forced exit if requested.
        }
        if (forceShutdown && exitAction != null) {
            exitAction.accept(WATCHDOG_EXIT_CODE);
        }
    }

    static String summarizeThrowable(Throwable error) {
        if (error == null) {
            return "unknown";
        }
        StringBuilder sb = new StringBuilder(96);
        sb.append(error.getClass().getSimpleName());
        if (error.getMessage() != null && !error.getMessage().isEmpty()) {
            sb.append(": ").append(error.getMessage());
        }
        Throwable root = error;
        for (int depth = 0; depth < MAX_CAUSE_DEPTH; depth++) {
            Throwable next = root.getCause();
            if (next == null || next == root) {
                break;
            }
            root = next;
        }
        if (root != error) {
            sb.append(" (cause: ").append(root.getClass().getSimpleName());
            if (root.getMessage() != null && !root.getMessage().isEmpty()) {
                sb.append(": ").append(root.getMessage());
            }
            sb.append(')');
        }
        return sb.toString();
    }

    static String formatLiveNonDaemonThreads(Thread exclude) {
        Map<Thread, StackTraceElement[]> allStacks = Thread.getAllStackTraces();
        StringBuilder sb = new StringBuilder(128);
        int shown = 0;
        int total = 0;
        for (Map.Entry<Thread, StackTraceElement[]> entry : allStacks.entrySet()) {
            Thread t = entry.getKey();
            if (t == null || t == exclude || t.isDaemon() || !t.isAlive()) {
                continue;
            }
            total++;
            if (shown < MAX_REPORTED_THREADS) {
                if (shown > 0) {
                    sb.append(", ");
                }
                sb.append(t.getName()).append('(').append(t.getState()).append(')');
                shown++;
            }
        }
        if (total == 0) {
            return "none";
        }
        if (total > shown) {
            sb.append(", +").append(total - shown).append(" more");
        }
        return sb.toString();
    }

    static void resetPreloadFlagForTests() {
        PRELOADED.set(false);
    }
}
