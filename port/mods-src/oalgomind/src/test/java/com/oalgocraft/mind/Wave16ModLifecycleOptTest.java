package com.oalgocraft.mind;

import com.oalgocraft.mind.api.MindContext;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Wave 16 Track 8 {@link OalgoMindMod} startup reflection, bounded daemon parallel
 * shutdown, shutdown target coverage, and strict client/fbxskins import isolation.
 */
class Wave16ModLifecycleOptTest {

    public static final class SampleInitPriority {
        public static void getInstance() { }
        public static void register(MindContext ctx) { }
        public static void register() { }
    }

    public static final class SampleContextOnlyInit {
        public static void install(MindContext ctx) { }
    }

    @Test
    void shutdownTargetsIncludeWorldSessionController() throws Exception {
        Field f = OalgoMindMod.class.getDeclaredField("SHUTDOWN_TARGET_CLASSES");
        f.setAccessible(true);
        @SuppressWarnings("unchecked")
        List<String> targets = (List<String>) f.get(null);
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.core.WorldSessionController"),
                "OalgoMindMod.SHUTDOWN_TARGET_CLASSES must include WorldSessionController");
    }

    @Test
    void findBestStaticInitMethodPreservesPriorityWithoutExceptions() {
        Method m1 = OalgoMindMod.findBestStaticInitMethod(SampleInitPriority.class);
        Assertions.assertNotNull(m1);
        Assertions.assertEquals("register", m1.getName());
        Assertions.assertEquals(0, m1.getParameterCount());

        Method m2 = OalgoMindMod.findBestStaticInitMethod(SampleContextOnlyInit.class);
        Assertions.assertNotNull(m2);
        Assertions.assertEquals("install", m2.getName());
        Assertions.assertEquals(1, m2.getParameterCount());
        Assertions.assertEquals(MindContext.class, m2.getParameterTypes()[0]);

        Assertions.assertNull(OalgoMindMod.findBestStaticInitMethod(Object.class));
    }

    @Test
    void boundedParallelShutdownRunsConcurrentlyAndEnforcesTimeout() {
        AtomicInteger completed = new AtomicInteger();
        long t0 = System.nanoTime();
        boolean ok = OalgoMindMod.runBoundedParallelShutdown(List.of(
                () -> {
                    try {
                        Thread.sleep(100L);
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                    }
                    completed.incrementAndGet();
                },
                () -> {
                    try {
                        Thread.sleep(100L);
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                    }
                    completed.incrementAndGet();
                }
        ), 2_000L);
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0);
        Assertions.assertTrue(ok);
        Assertions.assertEquals(2, completed.get());
        Assertions.assertTrue(elapsedMs < 1_000L, "Parallel shutdown took too long: " + elapsedMs + " ms");

        // Hung action is bounded and interrupted cleanly on daemon threads.
        CountDownLatch interrupted = new CountDownLatch(1);
        boolean hungOk = OalgoMindMod.runBoundedParallelShutdown(List.of(
                () -> {
                    try {
                        Thread.sleep(10_000L);
                    } catch (InterruptedException e) {
                        interrupted.countDown();
                    }
                },
                () -> { }
        ), 120L);
        Assertions.assertFalse(hungOk);
        Assertions.assertDoesNotThrow(() -> Assertions.assertTrue(interrupted.await(1, TimeUnit.SECONDS),
                "Timed-out parallel shutdown worker must be interrupted"));
    }

    @Test
    void serverSafeCoreFilesHaveZeroClientAndZeroFbxSkinsImports() throws Exception {
        List<Path> serverSafeFiles = List.of(
                Path.of("src", "main", "java", "com", "oalgocraft", "mind", "OalgoMindMod.java"),
                Path.of("src", "main", "java", "com", "oalgocraft", "mind", "core", "OalgoMindConfig.java"),
                Path.of("src", "main", "java", "com", "oalgocraft", "mind", "core", "SessionDiscovery.java")
        );
        for (Path p : serverSafeFiles) {
            if (!Files.isRegularFile(p)) {
                continue;
            }
            String src = Files.readString(p, StandardCharsets.UTF_8);
            Assertions.assertFalse(src.contains("import net.minecraft.client."),
                    p + " must have zero net.minecraft.client imports");
            Assertions.assertFalse(src.contains("import net.neoforged.neoforge.client."),
                    p + " must have zero net.neoforged.neoforge.client imports");
            Assertions.assertFalse(src.contains("import " + "dev." + "fbxskins."),
                    p + " must have zero fbxskins direct imports");
        }
    }
}
