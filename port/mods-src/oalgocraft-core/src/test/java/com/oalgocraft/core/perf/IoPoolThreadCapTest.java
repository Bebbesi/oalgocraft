package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.util.Util;
import org.junit.jupiter.api.Test;

final class IoPoolThreadCapTest {
    @Test
    void resolvesClampedDefaultsOverridesAndKillSwitch() {
        assertEquals(16, IoPoolThreadCap.resolveMaxThreads(null, 1));
        assertEquals(16, IoPoolThreadCap.resolveMaxThreads("", 4));
        assertEquals(16, IoPoolThreadCap.resolveMaxThreads("   ", 8));
        assertEquals(32, IoPoolThreadCap.resolveMaxThreads(null, 16));
        assertEquals(64, IoPoolThreadCap.resolveMaxThreads(null, 32));
        assertEquals(64, IoPoolThreadCap.resolveMaxThreads(null, 128));

        assertEquals(0, IoPoolThreadCap.resolveMaxThreads("0", 16));
        assertEquals(0, IoPoolThreadCap.resolveMaxThreads(" 0 ", 32));
        assertEquals(24, IoPoolThreadCap.resolveMaxThreads("24", 4));
        assertEquals(96, IoPoolThreadCap.resolveMaxThreads("96", 32));

        assertEquals(32, IoPoolThreadCap.resolveMaxThreads("-5", 16));
        assertEquals(32, IoPoolThreadCap.resolveMaxThreads("invalid", 16));
    }

    @Test
    void createsBoundedTimedOutPoolAndFallsBackWhenDisabled() throws Exception {
        ExecutorService sentinel = Executors.newSingleThreadExecutor();
        AtomicBoolean fallbackCalled = new AtomicBoolean();
        try {
            ExecutorService disabled = IoPoolThreadCap.createIoExecutor(0, Thread::new, () -> {
                fallbackCalled.set(true);
                return sentinel;
            });
            assertTrue(fallbackCalled.get());
            assertSame(sentinel, disabled);
        } finally {
            sentinel.shutdownNow();
        }

        AtomicInteger threadIds = new AtomicInteger();
        ExecutorService capped = IoPoolThreadCap.createIoExecutor(4, r -> {
            Thread t = new Thread(r, "test-io-" + threadIds.incrementAndGet());
            t.setDaemon(true);
            return t;
        }, () -> {
            throw new AssertionError("Vanilla fallback must not run when capped");
        });
        try {
            assertTrue(capped instanceof ThreadPoolExecutor);
            ThreadPoolExecutor tpe = (ThreadPoolExecutor) capped;
            assertEquals(4, tpe.getCorePoolSize());
            assertEquals(4, tpe.getMaximumPoolSize());
            assertEquals(30L, tpe.getKeepAliveTime(TimeUnit.SECONDS));
            assertTrue(tpe.allowsCoreThreadTimeOut());
            assertTrue(tpe.getQueue() instanceof LinkedBlockingQueue<?>);

            int tasks = 24;
            CountDownLatch done = new CountDownLatch(tasks);
            for (int i = 0; i < tasks; i++) {
                capped.execute(done::countDown);
            }
            assertTrue(done.await(5, TimeUnit.SECONDS));
            assertTrue(threadIds.get() <= 4, "Pool must never exceed configured thread cap");
        } finally {
            capped.shutdownNow();
        }
    }

    @Test
    void mixinRegisteredAndTargetMatchesMc26_4() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertTrue(root.getAsJsonArray("mixins").toString().contains("\"UtilIoPoolCapMixin\""));
        }
        assertNotNull(Util.class.getDeclaredMethod("makeIoExecutor", String.class, boolean.class));
    }

    @Test
    void mixinUsesPriority1100AndRequire0ForKrenoCompat() throws Exception {
        byte[] bytes;
        try (var in = getClass().getResourceAsStream(
                "/com/oalgocraft/core/mixin/UtilIoPoolCapMixin.class")) {
            assertNotNull(in, "UtilIoPoolCapMixin.class must be on test classpath");
            bytes = in.readAllBytes();
        }
        var node = new org.objectweb.asm.tree.ClassNode();
        new org.objectweb.asm.ClassReader(bytes).accept(node, 0);

        Integer mixinPriority = null;
        if (node.invisibleAnnotations != null) {
            for (var ann : node.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(ann.desc) && ann.values != null) {
                    for (int i = 0; i < ann.values.size(); i += 2) {
                        if ("priority".equals(ann.values.get(i))) {
                            mixinPriority = (Integer) ann.values.get(i + 1);
                        }
                    }
                }
            }
        }
        assertEquals(1100, mixinPriority, "UtilIoPoolCapMixin must apply after default-priority overwrites");

        Integer wrapRequire = null;
        for (var m : node.methods) {
            if (!"oalgocraft$capIoThreadPool".equals(m.name) || m.visibleAnnotations == null) {
                continue;
            }
            for (var ann : m.visibleAnnotations) {
                if ("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(ann.desc)
                        && ann.values != null) {
                    for (int i = 0; i < ann.values.size(); i += 2) {
                        if ("require".equals(ann.values.get(i))) {
                            wrapRequire = (Integer) ann.values.get(i + 1);
                        }
                    }
                }
            }
        }
        assertEquals(0, wrapRequire, "UtilIoPoolCapMixin @WrapOperation must set require=0");
    }
}
