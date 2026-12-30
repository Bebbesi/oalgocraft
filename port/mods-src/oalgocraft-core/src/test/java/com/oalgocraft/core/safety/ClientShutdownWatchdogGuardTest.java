package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.*;

import com.mojang.blaze3d.platform.ClientShutdownWatchdog;
import java.io.IOException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.Minecraft;
import net.minecraft.client.main.GameConfig;
import org.junit.jupiter.api.Test;

class ClientShutdownWatchdogGuardTest {

    @Test
    void clientShutdownWatchdogLambdaSignatureMatchesMc264() throws Exception {
        Method m = ClientShutdownWatchdog.class.getDeclaredMethod(
                "lambda$startShutdownWatchdog$0",
                int.class,
                String.class,
                long.class,
                Minecraft.class,
                GameConfig.class,
                boolean.class);
        assertTrue(Modifier.isStatic(m.getModifiers()));
        assertEquals(void.class, m.getReturnType());
    }

    @Test
    void preloadForShutdownLoadsCoreWatchdogClassesOnce() {
        ClientShutdownWatchdogGuard.resetPreloadFlagForTests();
        int first = ClientShutdownWatchdogGuard.preloadForShutdown(
                ClientShutdownWatchdog.class.getClassLoader());
        assertTrue(
                first >= 12,
                "Expected at least 12 watchdog crash-report classes to preload cleanly, got " + first);

        // Second call must be an idempotent no-op.
        int second = ClientShutdownWatchdogGuard.preloadForShutdown(
                ClientShutdownWatchdog.class.getClassLoader());
        assertEquals(0, second);
    }

    @Test
    void preloadClassesHandlesMissingOptionalEntriesGracefully() {
        int loaded = ClientShutdownWatchdogGuard.preloadClasses(
                ClientShutdownWatchdogGuardTest.class.getClassLoader(),
                new String[] {
                        "java.lang.String",
                        "com.example.NonExistentOptionalClass$1",
                        "",
                        null,
                        "net.minecraft.server.dedicated.ServerWatchdog"
                });
        assertEquals(2, loaded);
    }

    @Test
    void detectsClosedModuleNoClassDefChainAndRejectsUnrelatedErrors() {
        IOException closedIo = new IOException("Module minecraft has been closed");
        ClassNotFoundException cnfe =
                new ClassNotFoundException("net.minecraft.server.dedicated.ServerWatchdog", closedIo);
        NoClassDefFoundError ncdfe =
                new NoClassDefFoundError("net/minecraft/server/dedicated/ServerWatchdog");
        ncdfe.initCause(cnfe);

        assertTrue(ClientShutdownWatchdogGuard.isClosedModuleFailure(ncdfe));
        assertTrue(ClientShutdownWatchdogGuard.isClosedModuleFailure(cnfe));
        assertTrue(ClientShutdownWatchdogGuard.isClosedModuleFailure(closedIo));
        assertFalse(ClientShutdownWatchdogGuard.isClosedModuleFailure(new IllegalStateException("other")));
        assertFalse(ClientShutdownWatchdogGuard.isClosedModuleFailure(new IOException("disk full")));
        assertFalse(ClientShutdownWatchdogGuard.isClosedModuleFailure(null));
    }

    @Test
    void handleWatchdogThrowableHonorsForceShutdownWithoutThrowing() {
        IOException closedIo = new IOException("Module minecraft has been closed");
        NoClassDefFoundError ncdfe =
                new NoClassDefFoundError("net/minecraft/server/dedicated/ServerWatchdog");
        ncdfe.initCause(new ClassNotFoundException("net.minecraft.server.dedicated.ServerWatchdog", closedIo));

        AtomicInteger exitCode = new AtomicInteger(0);
        assertDoesNotThrow(() -> ClientShutdownWatchdogGuard.handleWatchdogThrowable(
                "post-main", 1L, true, ncdfe, exitCode::set));
        assertEquals(ClientShutdownWatchdogGuard.WATCHDOG_EXIT_CODE, exitCode.get());

        AtomicInteger nonForcedExit = new AtomicInteger(0);
        assertDoesNotThrow(() -> ClientShutdownWatchdogGuard.handleWatchdogThrowable(
                "window close callback", 1L, false, ncdfe, nonForcedExit::set));
        assertEquals(0, nonForcedExit.get());

        String summary = ClientShutdownWatchdogGuard.summarizeThrowable(ncdfe);
        assertTrue(summary.contains("NoClassDefFoundError"));
        assertTrue(summary.contains("Module minecraft has been closed"));

        String threads = ClientShutdownWatchdogGuard.formatLiveNonDaemonThreads(null);
        assertNotNull(threads);
        assertFalse(threads.isEmpty());
    }
}
